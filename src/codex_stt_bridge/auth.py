"""Read and refresh the existing local Codex OAuth session."""

from __future__ import annotations

import json
import os
import queue
import select
import shutil
import stat
import subprocess  # nosec B404
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, TypedDict

from codex_stt_bridge import __version__

WINDOWS = os.name == "nt"


class _AppServerOptions(TypedDict, total=False):
    env: dict[str, str]


class AuthError(RuntimeError):
    """A safe, user-facing authentication failure."""


class AuthTimeout(AuthError):
    """The Codex app-server did not answer before the refresh deadline."""


@dataclass(frozen=True)
class CodexCredentials:
    access_token: str = field(repr=False)
    account_id: str = field(repr=False)


def default_auth_path() -> Path:
    configured = os.environ.get("CODEX_AUTH_PATH")
    if configured:
        return Path(configured).expanduser()
    home = os.environ.get("CODEX_HOME") or "~/.codex"
    return Path(home).expanduser() / "auth.json"


def read_credentials(auth_path: Path) -> CodexCredentials:
    try:
        auth_stat = auth_path.stat()
    except FileNotFoundError as exc:
        raise AuthError(
            f"Codex auth is missing at {auth_path}; run `codex login` first"
        ) from exc

    if not stat.S_ISREG(auth_stat.st_mode):
        raise AuthError("Codex credentials must be stored in a regular file")
    if os.name == "posix":
        permissions = stat.S_IMODE(auth_stat.st_mode)
        if permissions != 0o600:
            raise AuthError(
                f"Codex auth permissions are {permissions:o}; "
                f"run `chmod 600 {auth_path}`"
            )

    try:
        payload = json.loads(auth_path.read_text(encoding="utf-8"))
        tokens = payload["tokens"]
        access_token = tokens["access_token"]
        account_id = tokens["account_id"]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        raise AuthError(
            f"Codex auth at {auth_path} is incomplete; run `codex login` again"
        ) from exc

    if not isinstance(access_token, str) or not access_token:
        raise AuthError("Codex access token is missing")
    if not isinstance(account_id, str) or not account_id:
        raise AuthError("Codex account id is missing")

    return CodexCredentials(
        access_token=access_token,
        account_id=account_id,
    )


def _windows_npm_binary(shim: Path) -> Path | None:
    scope = shim.parent / "node_modules" / "@openai"
    package = scope / "codex"
    for vendor in (
        *scope.glob("codex-win32-*/vendor"),
        *package.glob("node_modules/@openai/codex-win32-*/vendor"),
        package / "vendor",
    ):
        for binary in vendor.glob("*-pc-windows-msvc/bin/codex.exe"):
            if binary.is_file():
                return binary
    return None


def _windows_cli_candidates() -> tuple[str | None, Path | None]:
    shim = shutil.which("codex.cmd")
    return shutil.which("codex.exe"), _windows_npm_binary(Path(shim)) if shim else None


def resolve_codex_binary() -> str:
    configured = os.environ.get("CODEX_CLI_PATH")
    candidates: list[str | Path | None]
    if WINDOWS:
        candidates = [configured, *_windows_cli_candidates()]
    else:
        candidates = [
            configured,
            shutil.which("codex"),
            "~/.local/bin/codex",
            "~/.local/node_modules/.bin/codex",
            "/Applications/Codex.app/Contents/Resources/codex",
        ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if WINDOWS and path.suffix.lower() != ".exe":
            continue
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.absolute())
    raise AuthError(
        "Codex CLI was not found. Set CODEX_CLI_PATH to the Codex executable."
    )


def _response_lines(stdout: IO[bytes], deadline: float) -> Iterator[bytes]:
    pending = b""
    while (remaining := deadline - time.monotonic()) > 0:
        if not WINDOWS and not select.select([stdout], [], [], remaining)[0]:
            break
        chunk = stdout.read(4096)
        if not chunk:
            return
        *lines, pending = (pending + chunk).split(b"\n")
        for line in [*lines, pending]:
            if len(line) > 1024 * 1024:
                raise AuthError("Codex auth refresh returned an oversized message")
        yield from lines
    raise AuthTimeout("Codex auth refresh timed out")


def _exchange(process: subprocess.Popen[bytes], deadline: float) -> bool:
    stdin, stdout = process.stdin, process.stdout
    if stdin is None or stdout is None:
        raise AuthError("Codex auth refresh could not open stdio")
    responses = _response_lines(stdout, deadline)
    initialize = {
        "id": 1,
        "method": "initialize",
        "params": {
            "clientInfo": {"name": "codex-stt-bridge", "version": __version__},
            "capabilities": {"experimentalApi": True, "optOutNotificationMethods": []},
        },
    }
    initialized = {"method": "initialized", "params": {}}
    account_read = {
        "id": 2,
        "method": "account/read",
        "params": {"refreshToken": True},
    }

    def send(message: Mapping[str, object]) -> None:
        stdin.write((json.dumps(message) + "\n").encode())
        stdin.flush()

    def confirmed(request_id: int) -> bool:
        for line in responses:
            try:
                response = json.loads(line)
            except ValueError:
                continue
            if isinstance(response, dict) and response.get("id") == request_id:
                return "result" in response and "error" not in response
        return False

    try:
        send(initialize)
        if not confirmed(1):
            return False
        send(initialized)
        send(account_read)
        return confirmed(2)
    except (OSError, ValueError) as exc:
        raise AuthError(
            "Codex auth refresh lost its connection to the app-server"
        ) from exc


def _exchange_on_windows(process: subprocess.Popen[bytes], deadline: float) -> bool:
    result: queue.Queue[bool | AuthError] = queue.Queue(maxsize=1)

    def exchange() -> None:
        try:
            result.put(_exchange(process, deadline))
        except AuthError as exc:
            result.put(exc)

    # Windows select() handles sockets only. Killing app-server releases its pipe.
    threading.Thread(target=exchange, daemon=True).start()
    try:
        value = result.get(timeout=max(0.0, deadline - time.monotonic()))
    except queue.Empty as exc:
        raise AuthTimeout("Codex auth refresh timed out") from exc
    if isinstance(value, AuthError):
        raise value
    return value


def _refresh_via_app_server(
    binary: str, *, timeout: float, codex_home: Path | None = None
) -> bool:
    arguments = [binary, "app-server", "--listen", "stdio://"]
    options: _AppServerOptions = {}
    if codex_home is not None:
        arguments += ["-c", 'cli_auth_credentials_store="file"']
        options["env"] = {**os.environ, "CODEX_HOME": str(codex_home)}

    deadline = time.monotonic() + timeout
    try:
        process = subprocess.Popen(
            arguments,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=False,
            bufsize=0,
            **options,
        )
    except OSError as exc:
        raise AuthError("Codex auth refresh could not start the app-server") from exc

    try:
        exchange = _exchange_on_windows if WINDOWS else _exchange
        return exchange(process, deadline)
    finally:
        if process.stdin is not None:
            process.stdin.close()
        try:
            process.wait(timeout=max(0.0, min(0.25, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        finally:
            if process.stdout is not None:
                process.stdout.close()


def refresh_credentials(
    auth_path: Path, previous: CodexCredentials, *, deadline: float
) -> CodexCredentials:
    auth_path = auth_path.resolve()
    if os.path.normcase(auth_path.name) != "auth.json":
        raise AuthError("Automatic refresh requires the profile's auth.json file")

    current = _read_same_account(auth_path, previous)
    if current.access_token != previous.access_token:
        return current

    timeout = min(30.0, deadline - time.monotonic())
    if timeout <= 0:
        raise AuthTimeout("Codex auth refresh timed out")
    if not _refresh_via_app_server(
        resolve_codex_binary(), timeout=timeout, codex_home=auth_path.parent
    ):
        raise AuthError("Codex did not confirm the auth refresh request")
    current = _read_same_account(auth_path, previous)
    if current.access_token == previous.access_token:
        raise AuthError(
            "Codex did not update the token. Run codex login for this profile."
        )
    return current


def _read_same_account(auth_path: Path, previous: CodexCredentials) -> CodexCredentials:
    current = read_credentials(auth_path)
    if current.account_id != previous.account_id:
        raise AuthError("The Codex profile changed account while transcribing")
    return current
