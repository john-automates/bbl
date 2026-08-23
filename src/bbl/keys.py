"""Dotted Studio key parsing. Unknown keys warn but still pass through."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

Scope = Literal["process", "machine", "filament", "object", "plate", "unknown"]

_PRINTCONFIG_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_KV = re.compile(r"^([^=]+)=(.*)$", re.S)


@dataclass
class Override:
    raw: str
    key: str
    value: str
    scope: Scope
    index: int | None = None
    dotted: str = ""
    looks_like_printconfig: bool = True


def looks_like_key(key: str) -> bool:
    return bool(_PRINTCONFIG_KEY.match(key))


def parse_dotted(token: str) -> tuple[Scope, int | None, str]:
    t = token.strip()
    # filament[0].nozzle_temperature
    m = re.match(r"^(filament)\[(\d+)\]\.(.+)$", t)
    if m:
        return "filament", int(m.group(2)), m.group(3)
    m = re.match(r"^(process|machine|printer|filament|object|plate)\.(.+)$", t)
    if m:
        scope = m.group(1)
        if scope == "printer":
            scope = "machine"
        return scope, None, m.group(2)  # type: ignore[return-value]
    return "unknown", None, t


def parse_assignment(text: str) -> Override:
    m = _KV.match(text)
    if not m:
        raise ValueError(f"expected KEY=VALUE, got {text!r}")
    dotted, value = m.group(1).strip(), m.group(2)
    scope, index, key = parse_dotted(dotted)
    # object.Body.wall_loops → last segment is the PrintConfig key
    if "." in key and scope in ("object", "plate"):
        key = key.rsplit(".", 1)[-1]
    return Override(
        raw=text,
        key=key,
        value=value,
        scope=scope,  # type: ignore[arg-type]
        index=index,
        dotted=dotted,
        looks_like_printconfig=looks_like_key(key),
    )


def coerce_into(existing: Any, value: str) -> Any:
    """Keep array-shaped PrintConfig values as arrays when replacing."""
    if isinstance(existing, list):
        if "," in value and not value.strip().startswith("["):
            parts = [p.strip() for p in value.split(",")]
            if len(parts) == len(existing):
                return parts
            if len(parts) == 1:
                return [parts[0]] * len(existing)
            return parts
        return [value] * (len(existing) or 1)
    return value


def cli_flag(key: str, value: str) -> str:
    # Official parser accepts hyphenated names (wiki: --curr-bed-type).
    # Underscores are rejected as "Invalid option --layer_height".
    hyphen = key.replace("_", "-")
    return f"--{hyphen}={value}"
