"""Transcribe with one time budget shared by the request, refresh, and retry."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from codex_stt_bridge.auth import (
    AuthError,
    AuthTimeout,
    CodexCredentials,
    default_auth_path,
    read_credentials,
    refresh_credentials,
)
from codex_stt_bridge.constants import (
    DEFAULT_MAX_AUDIO_BYTES,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_TIMEOUT_SECONDS,
    SUPPORTED_AUDIO_TYPES,
)
from codex_stt_bridge.errors import TranscriptionError as TranscriptionError


class UnauthorizedError(TranscriptionError):
    """The cached Codex access token is no longer accepted."""


def _request_transcript(
    audio_path: Path,
    credentials: CodexCredentials,
    *,
    deadline: float,
    max_audio_bytes: int,
) -> str:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TranscriptionError("Codex transcription timed out", kind="timeout")
    payload = json.dumps(
        [
            str(audio_path),
            [credentials.access_token, credentials.account_id],
            remaining,
            max_audio_bytes,
        ]
    ).encode("ascii")
    try:
        # A socket timeout alone cannot bound DNS, uploads, or trickling response bytes.
        worker = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import runpy, sys; sys.path.insert(0, sys.argv[1]); "
                "runpy.run_module('codex_stt_bridge._network', run_name='__main__')",
                str(Path(__file__).resolve().parents[1]),
            ],
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=max(0.0, deadline - time.monotonic()),
            check=True,
        )
        result = json.loads(worker.stdout)
    except subprocess.TimeoutExpired as exc:
        raise TranscriptionError(
            "Codex transcription timed out", kind="timeout"
        ) from exc
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        raise TranscriptionError("Codex transcription worker failed") from exc
    if "text" in result and isinstance(text := result["text"], str):
        return text
    if result["kind"] == "unauthorized":
        raise UnauthorizedError(
            "Codex rejected the login. Run codex login for this profile.", kind="auth"
        )
    raise TranscriptionError(result["message"], kind=result["kind"])


def transcribe_audio(
    audio_path: Path,
    *,
    auth_path: Path | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_audio_bytes: int = DEFAULT_MAX_AUDIO_BYTES,
) -> str:
    if not 0 < timeout <= MAX_TIMEOUT_SECONDS:
        raise ValueError(
            f"timeout must be above 0 and at most {MAX_TIMEOUT_SECONDS} seconds"
        )
    deadline = time.monotonic() + timeout
    audio_path = audio_path.expanduser().resolve()
    if not audio_path.is_file():
        raise TranscriptionError(
            f"Audio file does not exist: {audio_path}", kind="input"
        )

    size = audio_path.stat().st_size
    if size == 0:
        raise TranscriptionError("Audio file is empty", kind="input")
    if size > max_audio_bytes:
        limit_mib = max_audio_bytes // (1024 * 1024)
        raise TranscriptionError(
            f"Audio file exceeds the {limit_mib} MiB limit", kind="too_large"
        )
    if audio_path.suffix.lower() not in SUPPORTED_AUDIO_TYPES:
        supported = ", ".join(sorted(SUPPORTED_AUDIO_TYPES))
        raise TranscriptionError(
            f"Unsupported audio extension {audio_path.suffix or '<none>'}; "
            f"expected one of: {supported}",
            kind="unsupported_audio",
        )

    resolved_auth_path = (auth_path or default_auth_path()).expanduser().resolve()
    try:
        return _transcribe_with_refresh(
            audio_path, resolved_auth_path, deadline, max_audio_bytes
        )
    except AuthTimeout as exc:
        raise TranscriptionError(str(exc), kind="timeout") from exc
    except (AuthError, UnauthorizedError) as exc:
        raise TranscriptionError(str(exc), kind="auth") from exc


def _transcribe_with_refresh(
    audio_path: Path, auth_path: Path, deadline: float, max_audio_bytes: int
) -> str:
    credentials = read_credentials(auth_path)
    try:
        return _request_transcript(
            audio_path, credentials, deadline=deadline, max_audio_bytes=max_audio_bytes
        )
    except UnauthorizedError:
        refreshed = refresh_credentials(auth_path, credentials, deadline=deadline)
    return _request_transcript(
        audio_path, refreshed, deadline=deadline, max_audio_bytes=max_audio_bytes
    )
