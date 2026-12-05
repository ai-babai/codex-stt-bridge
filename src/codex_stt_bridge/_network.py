"""Single bounded HTTPS attempt, run in a disposable subprocess."""

from __future__ import annotations

import json
import platform
import sys
import uuid
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from codex_stt_bridge.auth import CodexCredentials
from codex_stt_bridge.constants import (
    MAX_RESPONSE_BYTES,
    MULTIPART_FILE_FIELD,
    ORIGINATOR,
    RESPONSE_TEXT_FIELD,
    SUPPORTED_AUDIO_TYPES,
    TRANSCRIPTION_ENDPOINT,
    TRANSCRIPTION_HOST,
)
from codex_stt_bridge.errors import TranscriptionError

HTTP_ERROR_KINDS = {413: "too_large", 415: "unsupported_audio", 429: "rate_limit"}


class _RejectRedirects(HTTPRedirectHandler):
    """Fail closed so credential headers never follow an HTTP redirect."""

    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


def _safe_filename(audio_path: Path) -> str:
    filename = audio_path.name
    for unsafe in ("\\", '"', "\r", "\n"):
        filename = filename.replace(unsafe, "_")
    return filename or "audio"


def _multipart_body(audio_path: Path, max_audio_bytes: int) -> tuple[bytes, str]:
    boundary = f"----codex-stt-bridge-{uuid.uuid4().hex}"
    prefix = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{MULTIPART_FILE_FIELD}"; '
        f'filename="{_safe_filename(audio_path)}"\r\n'
        f"Content-Type: {SUPPORTED_AUDIO_TYPES[audio_path.suffix.lower()]}\r\n\r\n"
    ).encode()
    suffix = f"\r\n--{boundary}--\r\n".encode()
    try:
        with audio_path.open("rb") as stream:
            audio = stream.read(max_audio_bytes + 1)
    except OSError as exc:
        raise TranscriptionError("Could not read the audio file", kind="input") from exc
    if not audio:
        raise TranscriptionError("Audio file is empty", kind="input")
    if len(audio) > max_audio_bytes:
        raise TranscriptionError(
            "Audio exceeds the upload size limit", kind="too_large"
        )
    return b"".join((prefix, audio, suffix)), boundary


def _validate_endpoint() -> None:
    parsed = urlparse(TRANSCRIPTION_ENDPOINT)
    if parsed.scheme != "https" or parsed.hostname != TRANSCRIPTION_HOST:
        raise TranscriptionError(
            "Refusing to send Codex credentials to an unexpected endpoint"
        )


def request_transcript(
    audio_path: Path,
    credentials: CodexCredentials,
    *,
    timeout: float,
    max_audio_bytes: int,
) -> str:
    _validate_endpoint()
    body, boundary = _multipart_body(audio_path, max_audio_bytes)
    system = platform.system() or "unknown"
    machine = platform.machine() or "unknown"

    request = Request(
        TRANSCRIPTION_ENDPOINT,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {credentials.access_token}",
            "ChatGPT-Account-Id": credentials.account_id,
            "originator": ORIGINATOR,
            "User-Agent": f"Codex Desktop/unknown ({system}; {machine})",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        },
    )

    try:
        opener = build_opener(_RejectRedirects())
        with opener.open(request, timeout=timeout) as response:
            response_data = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if exc.code == 401:
            raise TranscriptionError("Codex auth expired", kind="unauthorized") from exc
        raise TranscriptionError(
            f"Codex transcription backend returned HTTP {exc.code}",
            kind=HTTP_ERROR_KINDS.get(exc.code, "backend"),
        ) from exc
    except TimeoutError as exc:
        raise TranscriptionError(
            "Codex transcription timed out", kind="timeout"
        ) from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise TranscriptionError(
                "Codex transcription timed out", kind="timeout"
            ) from exc
        raise TranscriptionError(
            "Codex transcription backend is unavailable", kind="network"
        ) from exc

    return _parse_transcript(response_data)


def _parse_transcript(response_data: bytes) -> str:
    if len(response_data) > MAX_RESPONSE_BYTES:
        raise TranscriptionError("Codex transcription response is unexpectedly large")

    try:
        payload = json.loads(response_data)
        text = payload[RESPONSE_TEXT_FIELD]
    except (UnicodeError, ValueError, KeyError, TypeError) as exc:
        raise TranscriptionError(
            "Codex transcription backend returned an incompatible response"
        ) from exc

    if not isinstance(text, str):
        raise TranscriptionError("Codex transcription response has no text")
    transcript = text.strip()
    if not transcript:
        raise TranscriptionError("Codex transcription response is empty")
    return transcript


def main() -> None:
    try:
        # Credentials travel only through the dedicated stdin pipe.
        audio_path, credentials, timeout, max_audio_bytes = json.load(sys.stdin.buffer)
        text = request_transcript(
            Path(audio_path),
            CodexCredentials(*credentials),
            timeout=timeout,
            max_audio_bytes=max_audio_bytes,
        )
        result = {"text": text}
    except TranscriptionError as exc:
        result = {"kind": exc.kind, "message": str(exc)}
    except (OSError, HTTPException):
        result = {"kind": "network", "message": "Codex transcription request failed"}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True).encode("ascii"))


if __name__ == "__main__":
    main()
