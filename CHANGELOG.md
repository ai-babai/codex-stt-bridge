# Changelog

## 0.2.2 — 2026-12-05

- Bound transcription, OAuth refresh and the single retry to one time budget.
- Refresh the selected file-backed Codex profile and retry only with a changed
  token for the same account. Read app-server pipes on Windows.
- Release BB plugin 0.1.1 with the updated SDK and lockfile, a 25 MiB input
  limit, explicit failure messages, and process-tree cleanup on cancellation.

- Added an optional BB 0.48+ voice-input plugin that invokes the existing
  `codex-stt` CLI on the BB server, with private temporary files, cancellation,
  bounded output and no credential access or child-output logging.
- Verified BB WebM/WAV dispatch on macOS with the unchanged internal
  transcription contract and documented the integration in English/Russian.

## 0.2.1 — 2026-08-21

- Fixed Codex OAuth refresh with the current app-server handshake:
  `initialize` → `initialized` → `account/read` with `refreshToken: true`.
- Kept app-server stdio unbuffered so initialization notifications cannot hide
  a buffered refresh response from the timeout guard.

## 0.2.0 — 2026-07-24

- Renamed the project and Python package to `codex-stt-bridge` while keeping
  the stable `codex-stt` command.
- Repositioned the bridge as an agent-independent voice-to-text CLI with
  examples for Hermes Agent and OpenClaw.
- Clarified ChatGPT plan and subscription-based Codex login support without
  implying that the internal transcription endpoint is an official plan
  entitlement.
- Added safe desktop and headless instructions for creating `auth.json`
  through the official Codex CLI.
- Made English the primary documentation language and added complete Russian
  versions of the user, operations, security, architecture, compatibility,
  troubleshooting, and contribution guides.
- Updated repository guidance for public distribution.

## 0.1.0 — 2026-07-24

- Added a standalone `codex-stt` command.
- Added Codex OAuth loading and one-time refresh through Codex app-server.
- Added direct OGG/Opus upload to the Codex Desktop transcription backend.
- Added atomic mode-`0600` transcript output.
- Rejected HTTP redirects so OAuth headers cannot follow the request to
  another URL.
- Added strict auth-file permission checks, an audio-extension allowlist,
  bounded response reads and explicit rejection of empty transcripts.
- Modernized package metadata and documented the contribution workflow.
- Added Dependabot monitoring for the committed uv lock.
- Added a Hermes command-provider configuration example.
- Documented architecture, security, operations, troubleshooting and the
  unsupported internal API compatibility boundary.
