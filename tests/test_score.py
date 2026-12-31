"""Portable checks of the Lichtspur compiler and the Metal worker protocol."""

import json
import unittest
from unittest.mock import Mock, patch

from paarlauf import metal, ram, score

SCORE = "[image]\nr=x\ng=y\nb=t\n[audio]\na=t"


def padded(size):
    # Count UTF-8 bytes, including comments and whitespace, without making long lines.
    block = "\n#" + "ä" * 256
    lines, extra = divmod(size - len(SCORE.encode()), len(block.encode()))
    return SCORE + block * lines + " " * extra


class Score(unittest.TestCase):
    def test_scoped_names_and_generated_metal(self):
        source = """[image]
phase = (x - y) / +2 # the comment and local name must stay private
r = sin(-phase)
g = max(phase, t)
b = mix(r, g, .5)
[audio]
phase = t * pi
a = cos(phase)
"""
        output = score.translate(source)
        self.assertNotIn("phase", output)
        self.assertNotIn("private", output)
        self.assertIn("float3 picture(float x, float y, float t)", output)
        self.assertIn("metal::sin((-v0))", output)
        self.assertIn("metal::max(v0,t)", output)
        self.assertIn("metal::mix(v1,v2,", output)
        self.assertIn("return float3(v1, v2, v3);", output)
        self.assertIn("float sound(float t)", output)
        self.assertIn("metal::cos(v0)", output)
        self.assertIn("return v1;", output)

    def test_sections_channels_and_bindings(self):
        for source in (
            "",
            "[audio]\na=0",
            SCORE.split("[audio]")[0],
            SCORE.replace("g=y", ""),
            SCORE + "\n[audio]",
            SCORE.replace("a=t", "a=r"),
            SCORE.replace("a=t", "a=x"),
            SCORE + "\na=0",
            SCORE + "\nsin=0",
            SCORE + "\nt=0",
            SCORE + "\npi=0",
            SCORE + "\n" + "v" * 33 + "=0",
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                score.translate(source)

    def test_formula_errors_report_only_the_line(self):
        literals = ["True", "0j", "1e999", "-1000001", "0xff", "0b10", "0o777", "1_000"]
        calls = ["sin()", "cos(1,2)", "pow(x)", "mix(1,2)", "myfunc(x)"]
        syntax = ["x**2", "x//2", "t%3", "(", "x if t else y", "x; extra=1", "{x}", "x=1"]
        names = ["unknown", "r", "x.y", "x[0]"]
        for expr in literals + calls + syntax + names:
            with self.subTest(expr=expr), self.assertRaisesRegex(ValueError, "^line 2$"):
                score.translate(SCORE.replace("r=x", "r=" + expr))

    def test_size_assignment_and_depth_boundaries(self):
        for valid, invalid in (
            (padded(65536), padded(65537)),
            (SCORE + "\n#" + " " * 1023, SCORE + "\n#" + " " * 1024),
            (SCORE + "\nq=" + " " * 1021 + "1", SCORE + "\nq=" + " " * 1022 + "1"),
            (SCORE + "\nq=" + "-" * 31 + "1", SCORE + "\nq=" + "-" * 32 + "1"),
            (SCORE + "\nq=1e6", SCORE + "\nq=1000001"),
        ):
            score.translate(valid)
            with self.assertRaises(ValueError):
                score.translate(invalid)
        valid = SCORE + "".join(f"\nq{i}=1" for i in range(188))
        score.translate(valid)
        with self.assertRaises(ValueError):
            score.translate(valid + "\nextra=1")

    def test_expression_budget_is_shared_by_both_sections(self):
        # 126 expressions of 19 nodes, three image channels and a three-node audio expression.
        expr = "+".join(["x"] * 10)
        helpers = "".join(f"q{i}={expr}\n" for i in range(126))
        source = SCORE.replace("r=x", helpers + "r=x")
        score.translate(source + "+t")
        with self.assertRaises(ValueError):
            score.translate(source + "+(-t)")


class MetalRenderer(unittest.TestCase):
    def setUp(self):
        self.control = Mock()
        self.run = self.enterContext(patch.object(metal, "run_process"))
        self.run.side_effect = [(0, b""), (0, b'{"device":"Apple Test"}')]
        with patch.object(metal, "supported", return_value=True):
            self.renderer = metal.Renderer("unused", self.control)
        self.run.reset_mock(side_effect=True)
        self.capture = b"\x00\n\xff\x80"
        self.enterContext(patch.object(ram, "SIZE", len(self.capture)))
        self.meta = dict(
            device="Apple Test",
            build_ns=55,
            buffer_bytes=4096,
            samples_ns=[900, 200, 500],
            gpu_samples_ns=[45, 120, 25],
        )

    def test_bad_device_probe(self):
        for probe in (b"[]", b'{"device":1}', b'{"device":"Apple Test\\n"}', b'{"device":"Other"}'):
            self.run.side_effect = [(0, b""), (0, probe)]
            with patch.object(metal, "supported", return_value=True), self.assertRaises(ValueError):
                metal.Renderer("unused", self.control)

    def test_oversize_and_invalid_scores_never_reach_the_worker(self):
        for source, status in ((padded(4097), "oversize"), (SCORE.replace("r=x", "r=bad"), "formula")):
            evidence = {"limit": 4096}
            self.assertIsNone(self.renderer.render(source, evidence, self.control))
            self.assertEqual(evidence["status"], status)
            self.assertEqual(evidence["bytes"], len(source.encode()))
            if status == "formula":
                self.assertEqual(evidence["error_line"], 2)
        self.run.assert_not_called()

    def test_only_generated_functions_reach_worker_and_medians_are_independent(self):
        self.run.return_value = (0, json.dumps(self.meta).encode() + b"\n" + self.capture)
        evidence = {"limit": 4096}
        source = padded(4096)
        self.assertEqual(self.renderer.render(source, evidence, self.control), self.capture)
        command, payload, _, control = self.run.call_args.args
        self.assertEqual(command, [self.renderer.executable])
        self.assertEqual(payload, score.translate(source).encode("ascii"))
        self.assertIs(control, self.control)
        self.assertEqual(self.run.call_args.kwargs["output_limit"], ram.SIZE + 2048)
        self.assertEqual(evidence["status"], "ok")
        for key, value in self.meta.items():
            self.assertEqual(evidence[key], value)
        self.assertEqual([evidence[k] for k in ("min_ns", "render_ns", "max_ns")], [200, 500, 900])
        self.assertEqual(evidence["gpu_ns"], 45)

    def test_nonzero_exit_is_a_runtime_failure(self):
        self.run.return_value = (1, b"")
        evidence = {"limit": 4096}
        self.assertIsNone(self.renderer.render(score.STARTER, evidence, self.control))
        self.assertEqual(evidence["status"], "runtime")

    def test_malformed_capture_and_inconsistent_metadata(self):
        def reject(header, raw):
            self.run.return_value = (0, header + b"\n" + raw)
            with self.assertRaises(ValueError):
                self.renderer.render(SCORE, {"limit": 4096}, self.control)

        header = json.dumps(self.meta).encode()
        reject(header, self.capture[:-1])
        reject(header, self.capture + b"!")
        reject(header.ljust(2049), self.capture)
        reject(b"invalid", self.capture)
        reject(b"[]", self.capture)
        for bad in (
            dict(device="Apple Other"),
            dict(build_ns=0),
            dict(buffer_bytes=True),
            dict(samples_ns=[10, 20]),
            dict(samples_ns=[10, 0, 40]),
            dict(gpu_samples_ns=[1, 2, True]),
            dict(gpu_samples_ns=[30_000_000_001, 2, 1]),
        ):
            with self.subTest(bad=bad):
                reject(json.dumps(self.meta | bad).encode(), self.capture)
