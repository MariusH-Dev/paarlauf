# Benchmark suites

**Recorded evidence profiles.** Use a versioned definition per task. Keep task inputs, environment, scoring rubric and evaluation recordings traceable. An external result is evidence about its original setup. Rebuild and remeasure it locally before calling it a local replay.

## Lichtspur on Apple Silicon

Can a model turn 4 KiB of formulas into a minute of fireflies over a lake, with sound that follows the motion? Lichtspur runs on a Mac with Apple Silicon, native arm64 Python 3.11+, Metal and the Xcode Command Line Tools. If the tools are missing, install them with `xcode-select --install`. Docker is unnecessary for this suite.

```sh
python3 -m paarlauf metal-check
python3 -m paarlauf ui --library --port 0 --workspace runs/lichtspur
```

The first command checks the GPU offline with a built-in test signal. Look for `"status": "ok"`, `"movement": true` and `"sound": true` in the JSON. To measure a local UTF-8 formula file, run `python3 -m paarlauf metal-check --score solution.txt --kib 4`. Both checks work without a model account.

The second command enables live runs. [Configure a provider](SETUP.md) and skip the Docker check for this suite. Open **Neuer Vergleich → Lichtspur · Metal**. Choose **Solo · ein Modell** or **Vergleich · zwei Varianten**. Select Glühwürmchen (4 KiB), Hafenstadt (16 KiB) or Polarnacht (64 KiB). Check recipients and costs in **Vorschau** before approval. Each variant gets one model call. Clear **Sekunden** to remove the model time limit. Shader compilation and three renders share a separate 30-second worker deadline.

The size limit counts UTF-8 source bytes, including spaces and comments. Open **Formelsprache und Startvorlage ansehen** to inspect the two sections. `[image]` defines `r`, `g` and `b` from position and time. `[audio]` defines amplitude `a` from time. Paarlauf [validates scalar expressions](../SECURITY.md) and generates two functions for a fixed [Metal worker](../paarlauf/metal_worker.m). The language excludes loops, imports and arbitrary shaders. Oversize or invalid submissions skip rendering.

The GPU renders each valid submission three times at 128 × 72 with 16 samples per pixel, 15 fps and 12 kHz mono sound. Render time includes submission and waiting for completion. GPU time sums Metal command execution intervals. Paarlauf reports the median of each separately, plus shader build time and the bytes allocated for the image and audio buffers. Total GPU memory use and real-time playback performance remain unknown.

In every second of the final capture at least one frame must change and the 16-bit audio sample range must reach 256. Choose **Aufnahme ansehen** or **Aufnahmen vergleichen** to judge the composition and synchronization yourself. For two clips, switch audio on the shared timeline. Compare timings on the same Mac under similar load. The [CPU tasks](#local-ram-demos) use a different language and size rule.

## MorphDemo reference

The Morpheus Tutorials publishes [the project and raw workspaces](https://github.com/TheMorpheus407/morphdemo-benchmark). Pin the [specification v1.1](https://github.com/TheMorpheus407/morphdemo-benchmark/blob/a50920019b9c9b37ef7849211caca90f3c05877f/SPEC.md), [starting prompt](https://github.com/TheMorpheus407/morphdemo-benchmark/blob/a50920019b9c9b37ef7849211caca90f3c05877f/prompt.txt) and [host description](https://github.com/TheMorpheus407/morphdemo-benchmark/blob/a50920019b9c9b37ef7849211caca90f3c05877f/ENVIRONMENT.json) together. Only provide those task inputs to candidates. Keep published solutions out of their workspace. Record possible prior exposure to public solutions.

Under the published rules one run produces three standalone Linux binaries of exactly 65,536, 16,384 and 4,096 bytes. Padding is allowed. Each runs for 50–70 seconds and generates visuals and sound in real time. Review synchronization, three distinguishable stages, transitions, the MORPH lettering and the progression from noise to order. Verify a fresh build, independent playback without external production assets or network, automatic exit and a separate Escape test. Apply the full pinned specification for acceptance.

The x86-64 NixOS environment includes an RTX 5090 and permits GPU work. Development time, iterations and token spend are unrestricted in the source task. Mark any bounded, macOS or otherwise changed run as an adaptation. Never bypass runner limits for fidelity. Source snapshots alone provide no verified timing or score.

## CPU-only adaptation for Apple Silicon

Use suite ID `cpu-av-mac-v1`. Supply a trusted harness that requests a 640 × 360 RGBA8 buffer at 30 frames per second and 48 kHz stereo float audio for 60 seconds. Each tick requests one frame and 1,600 stereo sample pairs. The submission computes both buffers on the CPU. The harness owns display, playback, timing and capture. Keep GPU compute and external assets unavailable to the submission. If enforcement is unverified, mark CPU compliance unknown.

Start with one original composition and no binary size requirement. Record size separately. Fix hardware, power mode, toolchain, thread allowance and build flags. Record initialization, peak memory, CPU time, frame time median and p95, missed deadlines, underruns, clipping and drift. Require 1,800 frames and 2,880,000 sample pairs with visible movement and audible output. Check timing independently of offline capture. Use separate runs for competing candidates on the same host.

## Evaluation and presentation

1. Save build, runtime and compliance outcomes per artifact. A missing class fails the reference set. Preserve other observations for diagnosis. Separate incomplete checks from proven failures.
2. Keep technical metrics alongside a blinded human comparison of movement, musical structure, synchronization and overall coherence. Freeze a rubric and reviewer protocol before evaluation. Record disagreements. Audio energy alone cannot establish musical quality.
3. Export opaque recording references plus hashes, dimensions, duration and evidence IDs under the owning scope. Let viewers switch sound between synchronized recordings. A viewer never executes a binary.
4. Keep external ratings, local technical results and human judgments in separate fields. A high audiovisual rating alone gives no basis for changing a backend workflow.

For a separate tooling study, [MorphCook CLI](https://github.com/TheMorpheus407/morphcook-cli-benchmark) illustrates varying the coding tool with model and task held fixed. Its public source release omits scores, token usage and costs. Preserve those fields as unknown unless independently measured.

## Inspect recordings

```sh
python3 -m paarlauf av examples/av-plan.json examples/av-attempts.json
python3 -m paarlauf report examples/av-plan.json examples/av-attempts.json --report-id av-1
```

The [example](../examples/av-attempts.json) intentionally has silent audio and one missing frame. A missing CPU enforcement check is unknown. A completed attempt with failed or unknown technical checks cannot claim acceptance. Manually reject a technically compliant output if it fails the frozen rubric. A reviewer's score never overrides a failed technical check.

Use the same plan and attempt layout as the [study contract](CONTRACT.md). Each observed attempt includes a host with OS, architecture, GPU, a frozen environment reference matching the plan and an exclusive-use flag. Record hardware, power, build configuration and thread allowance under that reference. Artifact flags are true, false or null. Use null or omit a measurement when unavailable. Drift is an absolute magnitude. Missing artifact classes fail the set. All bounded replays are adaptations.

- `cpu-av-mac-v1` expects one `cpu` artifact. Use the example's fields. Count deadlines, underruns and clipping separately. Timing diagnostics do not imply a subjective score.
- `morphdemo-v1.1` expects three classes named `65536`, `16384` and `4096`. Record `bytes`, `status`, `built`, `standalone`, `duration_s`, `movement`, `audible`, `auto_exit`, `escape`, `realtime` and an independent `spec_passed` attestation for the full pinned rules. No native executable is launched by this reader.
- Use blinded reviewer IDs with 1–5 integer scores for movement, music, sync and coherence. A difference on any dimension appears in `disagreements`. Recording objects have opaque `id` and `evidence_id` (letters, digits, underscores or hyphens), lowercase `sha256`, positive pixel `width` and `height` and `duration_s`. References are local metadata only. The operator controls which files can be opened.
- Open [review.html](../tools/review.html) locally in a modern browser. Supply two anonymized MP4 or WebM files up to 256 MiB each and their trusted SHA-256 values. The viewer verifies both hashes, lets you seek and switch audio, and corrects drift above 80 ms. Use independent timing measurements for acceptance.

## Raw capture and timing

`paarlauf scan frames.rgba stereo.f32` reads packed RGBA8 and little-endian interleaved stereo float32 samples. It hashes both streams, counts complete frames and sample pairs, reports partial units, detects RGB variation and checks for samples louder than 0.0001 in magnitude. Check counts as well as the partial flag. Extra frames or samples are rejected. These are diagnostic signals. A sample spike or a pixel change alone does not establish quality.

`paarlauf av-demo` times a built-in 60-second synthetic generator on Apple Silicon. It hashes each frame and audio buffer in memory. It does not display frames or play audio. Its size is the Python source size. Device coordination uses an exclusive advisory lock at `~/.paarlauf/device.lock` or `--device-lock PATH`. Other jobs, including local inference, must honor the same lock. The harness cannot exclude arbitrary system processes, certify submission CPU use or measure actual speaker underruns. Those fields remain unknown. No user binary or production workload is accepted.

## Local RAM demos

Use **Benchmark-Bibliothek → Bild & Musik** with `ui --library`. The three editable tasks adapt [MorphDemo v1.1](https://github.com/TheMorpheus407/morphdemo-benchmark/blob/main/SPEC.md) for a local CPU comparison. Each agent independently chooses C17, C++17 or GNU assembly and a rendering technique. The worker accepts a first line of `// language: c`, `// language: cpp` or `// language: asm` followed by the implementation of `void render(int frame, unsigned char *rgb, short *audio)`. Both get the same task, starter and Linux worker target. Assembly must export the position-independent C ABI function `render` for AArch64 (AAPCS64) or x86-64 (System V), as indicated by `worker_target`. The worker removes the first line before assembling with GNU as through GCC, without preprocessing. It links the result with the same C recording harness.

One pair uses a 4,096, 16,384 or 65,536 byte upper bound on the entire relocatable object, including symbols and relocations. The shared recording harness and linked libraries are outside the budget. The pinned compiler uses `-Os` and GNU C17 or GNU C++17, with exceptions and RTTI disabled in C++. The reference requires three exact standalone executable sizes in one submission. Keep the local results separate from the reference and from earlier JavaScript recordings.

A disposable offline Linux worker builds the program in memory-backed storage and runs it three times on a single CPU with no GPU. Build and capture share a 30-second worker deadline. Each process produces 900 frames at 15 fps. Each frame has a fresh 128 × 72 packed RGB buffer and 800 signed 16-bit mono samples at 12 kHz. Before evaluation Paarlauf saves the UTF-8 submission privately in the slot folder as `solution.c`, `solution.cpp`, `solution.s`, or `solution.js` for legacy templates. An invalid language marker produces `solution.txt`. The stored native submission includes its language marker and matches the source digest. It remains available after build failures. Compiled objects and executables disappear with the worker. A successful capture adds `capture.bin`. Older runs are unchanged. To discard saved code after a run, remove the private source files. The report and playback do not depend on them. Provider logs and OS buffering are outside its control.

Build time covers compilation and linking. Each render measurement starts before process launch and ends after the supervisor reads its output and observes exit. The dashboard shows the median and range, and computes offline throughput as 900 divided by the median in seconds. Agent work, container setup, build time, transfer to the host and signal checks are outside the render measurement. Measurements share the host with other workloads. One pair compares two implementations and cannot establish the fastest language. The three launches share a container. Measurements assume cooperative programs and do not certify resistance to manipulation.

New native runs show **Ressourcenverbrauch** after successful rendering. Binary size counts the linked ELF including the recording harness, excluding dynamically loaded libraries. CPU time is the median of user plus system time reported by Linux `wait4` for the demo processes. Each process flushes the last frame and waits while the supervisor reads `VmHWM` from its Linux process status. This avoids counting memory inherited from the Python supervisor before program startup. The displayed peak is the highest of three kernel estimates in KiB. It includes resident shared pages and the harness. The wall time also includes this sampling step. Keep worker versions and hardware fixed when comparing times. These fields are descriptive and missing from older attempts.

The technical checks cover the object limit, frame variation and sound variation. Excess size skips rendering. Every second of the last recording needs at least one changed frame and an audio sample range of 256 or more. A capture contains 24,883,200 RGB bytes followed by 1,440,000 little-endian PCM bytes. The local player verifies size and SHA-256 before serving recordings. It displays the two clips on one timeline with selectable audio. No submitted program runs in the browser.

Inspect synchronization, the three stages, typography, music and visual quality yourself. These checks do not prove creative merit, standalone native execution or real-time performance. The tool cannot prevent flashing content in generated recordings.
