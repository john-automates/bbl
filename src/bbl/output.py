"""JSON/human output helpers. Never emit access codes on stdout/stderr."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable


ACCESS_CODE_ENV = ("BAMBU_ACCESS_CODE",)
_REDACT_KEYS = {"access_code", "access-code", "password", "passwd"}


@dataclass
class State:
    json_mode: bool = False
    verbose: bool = False
    access_codes: set[str] = field(default_factory=set)


STATE = State()


class BblError(Exception):
    def __init__(self, message: str, *, code: int = 1, payload: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.payload = payload or {}


def remember_secret(value: str | None) -> None:
    if value and value.strip():
        STATE.access_codes.add(value.strip())


def redact(text: str) -> str:
    out = text
    for secret in STATE.access_codes:
        if secret:
            out = out.replace(secret, "***")
    # MQTT / FTPS / camera URLs that embed the code
    out = re.sub(r"(rtsps?://bblp:)[^@/\s]+", r"\1***", out, flags=re.I)
    out = re.sub(r"(ftps?://bblp:)[^@/\s]+", r"\1***", out, flags=re.I)
    return out


def _scrub(obj: Any) -> Any:
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower().replace("_", "-") in _REDACT_KEYS or str(k).lower() == "access_code":
                cleaned[k] = "***"
            else:
                cleaned[k] = _scrub(v)
        return cleaned
    if isinstance(obj, list):
        return [_scrub(x) for x in obj]
    if isinstance(obj, str):
        return redact(obj)
    return obj


def emit(
    data: dict[str, Any],
    human: str | Callable[[], str] | None = None,
    *,
    summary: str | None = None,
    next_cmds: list[str] | None = None,
) -> None:
    if summary:
        data.setdefault("summary", summary)
    if next_cmds is not None:
        data.setdefault("next", next_cmds)
    data = _scrub(data)
    if STATE.json_mode:
        sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        return
    if human is None:
        text = data.get("message") or json.dumps(data, indent=2, ensure_ascii=False)
    elif callable(human):
        text = human()
    else:
        text = human
    sys.stdout.write(redact(text).rstrip() + "\n")
    sys.stdout.flush()


def log(message: str) -> None:
    sys.stderr.write(redact(message).rstrip() + "\n")
    sys.stderr.flush()


def vlog(message: str) -> None:
    if STATE.verbose:
        log(message)


def fail(message: str, *, code: int = 1, **extra: Any) -> None:
    payload = {"ok": False, "error": message, **extra}
    if STATE.json_mode:
        sys.stdout.write(json.dumps(_scrub(payload), indent=2, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    else:
        sys.stderr.write(redact(message).rstrip() + "\n")
        sys.stderr.flush()
    raise SystemExit(code)
