"""Command-line interface for Codex STT Bridge."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from codex_stt_bridge import __version__
from codex_stt_bridge.auth import default_auth_path
from codex_stt_bridge.client import transcribe_audio
from codex_stt_bridge.constants import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_TIMEOUT_SECONDS,
)
from codex_stt_bridge.errors import TranscriptionError


def write_transcript(output_path: Path, transcript: str) -> None:
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: str | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            delete=False,
        ) as temporary:
            temporary_name = temporary.name
            temporary.write(transcript)
            temporary.write("\n")
        os.chmod(temporary_name, 0o600)
        os.replace(temporary_name, output_path)
    finally:
        if temporary_name and os.path.exists(temporary_name):
            os.unlink(temporary_name)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Transcribe audio using the current Codex Desktop OAuth session"
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument("--input", required=True, type=Path, help="input audio file")
    parser.add_argument("--output", type=Path, help="UTF-8 transcript file")
    parser.add_argument(
        "--language",
        help="accepted for Hermes compatibility; Codex currently auto-detects it",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
    )
    parser.add_argument("--auth-path", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0 < args.timeout <= MAX_TIMEOUT_SECONDS:
        print(
            "codex-stt: --timeout must be above 0 and at most "
            f"{MAX_TIMEOUT_SECONDS} seconds",
            file=sys.stderr,
        )
        return 2

    try:
        auth_path = (args.auth_path or default_auth_path()).expanduser().resolve()
        output_path = args.output.expanduser().resolve() if args.output else None
        if output_path is not None and output_path in {
            args.input.expanduser().resolve(),
            auth_path,
        }:
            raise TranscriptionError(
                "Output must differ from the input and login files", kind="input"
            )
        transcript = transcribe_audio(
            args.input,
            auth_path=auth_path,
            timeout=args.timeout,
        )
        if output_path:
            write_transcript(output_path, transcript)
        else:
            print(transcript)
    except TranscriptionError as exc:
        print(f"codex-stt: [{exc.kind}] {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"codex-stt: [input] file operation failed: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
