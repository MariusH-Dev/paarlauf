# Security and data handling

Paarlauf is a local, single-user tool. Keep the dashboard on loopback. Treat the
launch URL as a credential. Anyone who can use an active session may be able to
read its studies, inspect approved source files and authorize work.

## Before the first run

- Use a new, private `--workspace` for each trust boundary. Run without
  `--library` or `--repo` to keep model dispatch disabled. A live-enabled
  server can resume approved [scheduled work](docs/NIGHTS.md).
- Treat task files, prompts, model output and submitted code as untrusted.
  Review the selected files, tests, provider, model and limits. Client tools
  may add context or retain inputs. Some providers have no spending cap.
- Use only a trusted local Docker daemon and a reviewed, pinned image for
  [isolated evaluation](docs/RUNNER.md). A full-project snapshot may expose
  all tracked files. Prefer an explicit file list for scoped assignments.
- [Lichtspur](docs/SUITES.md#lichtspur-on-apple-silicon) builds its bundled
  Metal worker locally with Clang and runs it outside Docker. Use a trusted
  checkout and toolchain. The [formula translator](paarlauf/score.py) limits
  expression size and depth and generates code from allowed operations.
  Never pipe a submission directly into the worker. Use `metal-check --score`
  or the dashboard. Recordings can contain flashes or loud audio.
- Study journals, saved templates, code and recordings are local plaintext.
  Keep them out of source control and synced folders. Optional [request
  diagnostics](docs/CLAUDE_ANALYZER.md) write separate plaintext files under
  `~/.paarlauf/claude/` until removed. Review all exports before sharing.

## Reporting a concern

Contact the maintainer privately, using a private security advisory on the
hosting service if available. Include the version, operating system, impact
and a minimal synthetic example. Never include a real session URL, access
token, private code, provider transcript or raw workspace in an issue.
