# Internal Codex Desktop API compatibility

**English** | [Русский](API-COMPATIBILITY.ru.md)

## Status

The transcription endpoint used by this project is not a public OpenAI API.
Its contract was inferred from Codex Desktop behavior and
[`anthnykr/codex-voice`](https://github.com/anthnykr/codex-voice). The refresh
sequence follows the official
[`codex app-server` protocol](https://github.com/openai/codex/blob/ceb2ffb793b7b990b435e70b4d71ee86eba823c4/codex-rs/app-server/README.md#initialization).

Do not expect versioning, a changelog, or backward-compatibility guarantees.

## Verified matrix

Bridge 0.2.2 was verified on 2026-12-05:

- macOS 15.8.1 and BB 0.51.0 with plugin 0.1.1 transcribed synthetic Russian
  WebM/Opus and M4A/AAC through the configured BB voice service.
- Linux ARM64 and x86_64 passed the wheel and boundary checks on Python 3.11.
- Native Windows 11 x64 passed the wheel, app-server pipe and BB cancellation
  checks on Python 3.14 and Node.js 22, using test responses.

The 0.2.2 checks used existing OAuth on macOS and simulated expiration during
boundary tests. The earlier live OAuth refresh baseline follows.

| Component | Verified version or form |
| --- | --- |
| Bridge | `0.2.1` |
| Codex CLI | `0.145.0`, ChatGPT OAuth |
| Hermes Agent | `0.19.0`, upstream tag `v2026.7.20` |
| Server | Ubuntu 24.04, Python 3.12 |
| Input | Telegram OGG/Opus |
| Upstream reference | `anthnykr/codex-voice@ee4570c4ea71` |
| App-server protocol | `openai/codex@ceb2ffb793b7` |

Installation of the built package was also verified on Python 3.11. This
matrix does not guarantee that the internal endpoint will remain compatible
with later versions.

Additional integration check on `2026-10-29`: macOS 15.8.1, Python 3.13.2,
bridge 0.2.1, Codex CLI 0.165.0 and BB 0.48.0 with the optional BB plugin 0.1.0.
Synthetic Russian WebM/Opus and WAV were checked through BB's configured
voice service. This verifies transcription; an expired-token refresh with
this newer CLI was not forced. The endpoint contract below did not change.

## Current contract

| Part | Current value |
| --- | --- |
| Method | `POST` |
| URL | `https://chatgpt.com/backend-api/transcribe` |
| Authorization | `Bearer <tokens.access_token>` |
| Account header | `ChatGPT-Account-Id: <tokens.account_id>` |
| Originator | `Codex Desktop` |
| Body | `multipart/form-data` |
| File field | `file` |
| Success response | JSON object with string field `text` |
| OAuth refresh | Codex app-server stdio handshake in the selected file-backed profile. The bridge retries once after the access token changes for the same account. |

The bridge supports only `cli_auth_credentials_store = "file"`. A keyring is a
good general choice for Codex CLI, but this internal endpoint cannot be called
without a bearer token, and the bridge must not extract it from the OS
keychain through an unofficial workaround.

The selected authentication file follows `--auth-path`, `CODEX_AUTH_PATH`,
`$CODEX_HOME/auth.json`, then `~/.codex/auth.json`. After a 401, a file with
a different name can be used again once its token has been replaced externally.

All variable request constants are centralized in
`src/codex_stt_bridge/constants.py`.

## Likely compatibility breaks

### Endpoint

The hostname, path, API version, or transport may change. The bridge refuses
to send credential headers to any hostname other than `chatgpt.com` and does
not follow HTTP redirects. If the endpoint starts redirecting, stop the
integration until the new URL has been reviewed explicitly.

### Authentication

Potential changes include:

- the structure of `~/.codex/auth.json`;
- the names of `access_token` or `account_id`;
- required OAuth scopes;
- the account header format;
- cookie, device-binding, or proof-token requirements;
- refresh behavior through the Codex app server.

Do not bypass new authentication controls by copying browser cookies.

Loss of file-based authentication support is a breaking change. The safe
behavior is an explicit error and disabled STT provider.

### Multipart request

Potential changes include:

- the `file` field name;
- accepted MIME types;
- upload size limits;
- new required fields;
- required audio conversion.

### Response

The `text` field may be renamed or replaced by a stream, segments, or a nested
structure. Responses are limited to 1 MiB; oversized and empty transcripts
are treated as errors.

### Client identity

The backend may begin enforcing `originator`, Codex Desktop version,
`User-Agent`, operating system, or other headers.

## Interpreting HTTP errors

These are diagnostic hypotheses, not a guaranteed public contract:

| Status | Check first |
| ---: | --- |
| 400 | multipart shape, MIME type, new required fields |
| 401 | OAuth expiry and whether `account/read` refresh succeeded |
| 403 | entitlement, account header, new client attestation |
| 404 | changed endpoint or path |
| 413 | server-side size limit |
| 415 | changed MIME type or supported container |
| 429 | rate limit; do not add aggressive retries |
| 5xx | temporary backend failure or incompatibility |

## Safe update procedure

1. Confirm that normal Codex Desktop voice transcription still works.
2. Review recent changes in `anthnykr/codex-voice` and Codex CLI.
3. Use a short, non-sensitive recording that you own.
4. Record only:
   - UTC timestamp;
   - bridge and Codex CLI versions;
   - HTTP status;
   - exit code;
   - transcript length.
5. Do not retain request headers, auth JSON, audio bytes, response bodies, or
   transcript text.
6. Change constants and parsing as narrowly as possible.
7. Check the standalone CLI.
8. Check the configured agent command dispatch.
9. Check a new incoming voice message.
10. Update this document and `CHANGELOG.md`.

## When to stop using the bridge

Disable the provider and keep the agent text-only if the backend requires:

- browser cookies;
- bypassing device attestation;
- sending tokens to a third-party domain;
- manual modification of the Codex auth file;
- an unclear or unsafe credential flow.
