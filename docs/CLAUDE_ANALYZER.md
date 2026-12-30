# Inspect Claude Code requests locally

Use this to find out which instructions, history or tool descriptions fill the context window. Capture is optional and **off for every new approval**, including a resumed series. Use synthetic, non-sensitive inputs first. Reading captured requests can reveal identities in a blind comparison.

## Enable it for one job

1. Install Node.js with `node` on PATH and set up Claude Code for direct Anthropic access. Run `python3 -m paarlauf install-analyzer` once. The command fetches [Matt Pocock's agent-proxy](https://gist.github.com/mattpocock/5b3d76ea21f5f698aefded47a9cea3b1/e142f08fd2d1de0adc914355112d6f2b56386959) from GitHub at a fixed revision. It verifies the SHA-256 digest before writing `~/.paarlauf/claude/proxy.mjs`. Existing files with a different digest are rejected. The normal dashboard never downloads this code.
2. Start the dashboard with `--library` or `--repo PATH`. Choose a comparison, series or repository replay involving Claude. At preview, check **Claude-Anfragen lokal protokollieren** and review the separate provider approval. Reopen the preview after installation. Checking the box alone makes no calls.
3. After each Claude CLI invocation finishes, check the job status for the request count, any calls with zero captured requests and the folder name. On macOS press **Shift + Command + G** in Finder and enter `~/.paarlauf/claude/`. Open the matching folder. Resuming creates a separate folder if approved again.
4. Match files by their common timestamp and UUID. Read `*.request.json` as the complete original JSON request body and `*.md` as the corresponding request size analysis. Treat both as untrusted text. Token estimates are approximate. Use provider usage for accounting.

## Privacy and scope

The files are **unencrypted** and may include credentials embedded in prompts, source code, attachments, earlier replies, tool output and system instructions. HTTP headers and response streams are never written by this feature. Avoid shared or synchronized home directories. The capture directory is owner-only (0700), files are 0600, and data remains until manually deleted. These files are outside study storage and exports. Ordinary Paarlauf storage of inputs, results and terminal events still applies.

Only the approved job's Claude children, including Claude reviews, receive a temporary loopback endpoint. The bridge loads the pinned audit and Markdown functions, accepts uncompressed JSON up to 16 MiB for POST requests to `/v1/messages` and `/v1/messages/count_tokens`, and forwards those requests to `api.anthropic.com` over HTTPS. No global proxy or Claude settings change. Other providers, background schedules, setup probes, direct CLI experiments and separate Claude sessions are outside this scope.

This supports direct Anthropic routing only. Other routes, encodings or authentication setups can fail. A client ignoring the endpoint may still incur charges without producing a log. The count includes retries and token-count requests recorded before upstream success. It cannot prove complete coverage. Capture adds overhead. Use a consistent setting for comparisons and disable it for timing runs.

## Disable and remove

Leave the box unchecked next time. After active jobs end, delete the individual capture folders you no longer need. To remove the integration, delete only `~/.paarlauf/claude/proxy.mjs` as well. Removing the integration leaves studies readable. Deleting a study leaves private captures intact.

The offline transport test uses loopback with a simulated upstream. Real Claude Code authentication and routing still need a separately approved live check.
