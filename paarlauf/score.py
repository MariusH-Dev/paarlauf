"""Lichtspur: translate a bounded scalar score into two pure Metal functions.

No submitted identifier, literal, comment, or statement is passed through.
Only generated local names, formatted numbers and known operations reach Metal.
"""

import ast
import math
import re

from .report import require

UNARY = "sin cos tan asin acos atan abs sqrt floor ceil fract round exp exp2 log log2 sign".split()
BINARY = "min max pow atan2 fmod step".split()
TERNARY = "mix clamp smoothstep".split()
FUNCTIONS = {name: n for n, names in enumerate((UNARY, BINARY, TERNARY), 1) for name in names}
OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
STARTER = """[image]
# Define scalar helpers here, then assign r, g, b in [0,1].
r = 0.5 + 0.5 * sin(4*x + t)
g = 0.5 + 0.5 * cos(4*y - t)
b = 0.2
[audio]
# Replace this silent placeholder. Assign a in [-1,1].
a = 0"""

RULES = f"""Write an original audiovisual score for Lichtspur, a Mac Metal GPU benchmark.
Return just two sections in order, [image] and [audio]. Each line is a unique scalar
assignment like radius = sqrt(x*x+y*y). You can reuse previous names within a section.
Use lowercase ASCII letters, digits and underscores, beginning with a letter. Inputs:
t is time in seconds [0,60), pi is 3.14159265. In [image] only: x and y in [-1,1],
origin center, y up, width/height=16/9. Set r,g,b in [0,1]. In [audio] set a in [-1,1].
The GPU samples 4x4 per pixel at 128x72, 15 fps, and 12 kHz mono. Use only finite
decimal constants (magnitude <= 1e6), + - * /, parentheses, and these functions:
1 argument: {" ".join(UNARY)}
2 arguments: {" ".join(BINARY)}
3 arguments: {" ".join(TERNARY)}
Use Metal conventions, e.g. step(edge,x), smoothstep(lo,hi,x), mix(a,b,t).
At most 192 assignments, 1024 characters per line, 2400 expression nodes total,
nesting depth at most 32. No vectors, reassignment, loops, imports or external inputs.
Animate and vary sound during every second. Avoid flashes and sudden loud sounds.
Do not reproduce existing music or characters."""


class _Section:
    def __init__(self, image):
        self.image = image
        self.names = {"t": "t", "pi": "3.14159265f"}
        if image:
            self.names.update(x="x", y="y")
        self.lines = []
        self.nodes = 0

    def expression(self, node, depth=1):
        self.nodes += 1
        require(depth <= 32 and self.nodes <= 2400, "expression budget")

        def emit(child):
            return self.expression(child, depth + 1)

        if isinstance(node, ast.Name) and node.id in self.names:
            return self.names[node.id]
        if isinstance(node, ast.Constant) and type(node.value) in (float, int):
            n = node.value
            require(abs(n) <= 1e6 and math.isfinite(n), "finite number")
            return f"{n:.9e}f"
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return ("(-" if isinstance(node.op, ast.USub) else "(+") + emit(node.operand) + ")"
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            return f"({emit(node.left)} {OPS[type(node.op)]} {emit(node.right)})"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            require(not node.keywords and FUNCTIONS.get(name) == len(node.args), "function or arity")
            return f"metal::{name}(" + ",".join(map(emit, node.args)) + ")"
        raise ValueError("unsupported formula")

    def add(self, line):
        match = re.fullmatch(r"([a-z][a-z0-9_]{0,31})\s*=\s*([a-zA-Z0-9_+*/()., \t-]+)", line)
        require(match and len(line) <= 1024, "assignment")
        name, value = match.groups()
        require(not re.search(r"\b0[xXoObB]|\b[0-9][0-9_]*_", value), "decimal constant")
        require(name not in self.names and name not in FUNCTIONS, "new variable")
        expression = self.expression(ast.parse(value, mode="eval").body)
        local = f"v{len(self.lines)}"
        self.names[name] = local
        self.lines.append(f"float {local} = {expression};")

    def function(self):
        channels = "rgb" if self.image else "a"
        require(all(c in self.names for c in channels), "output channels")
        variables = ", ".join(self.names[c] for c in channels)
        if self.image:
            signature = "float3 picture(float x, float y, float t)"
            variables = f"float3({variables})"
        else:
            signature = "float sound(float t)"
        return signature + " {\n" + "\n".join(self.lines) + f"\nreturn {variables};\n}}\n"


def translate(source):
    require(isinstance(source, str) and len(source.encode()) <= 65536, "score size")
    image, audio = _Section(True), _Section(False)
    section = None
    for number, line in enumerate(source.splitlines(), 1):
        if len(line) > 1024:
            raise ValueError(f"line {number}")
        line = line.partition("#")[0].strip()
        if not line:
            continue
        if line == "[image]" and section is None:
            section = image
        elif line == "[audio]" and section is image:
            section = audio
        else:
            try:
                require(section is not None, "section")
                section.add(line)
                require(len(image.lines) + len(audio.lines) <= 192, "assignment budget")
                require(image.nodes + audio.nodes <= 2400, "expression budget")
            except (ValueError, SyntaxError, RecursionError, OverflowError):
                raise ValueError(f"line {number}") from None
    return image.function() + audio.function()
