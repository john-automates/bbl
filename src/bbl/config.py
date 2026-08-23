"""Named printer profiles in ~/.config/bbl/printers.toml (mode 0600)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bbl.output import remember_secret

CONFIG_DIR = Path(os.environ.get("BBL_CONFIG_DIR", Path.home() / ".config" / "bbl"))
PRINTERS_TOML = CONFIG_DIR / "printers.toml"


@dataclass
class PrinterProfile:
    name: str
    ip: str
    serial: str
    access_code: str
    model: str = ""

    def redacted(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ip": self.ip,
            "serial": self.serial,
            "access_code": "***",
            "model": self.model,
        }


def _ensure_dir() -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    return CONFIG_DIR


def load_printers() -> dict[str, PrinterProfile]:
    if not PRINTERS_TOML.is_file():
        return {}
    data = tomllib.loads(PRINTERS_TOML.read_text(encoding="utf-8"))
    block = data.get("printers") or data
    out: dict[str, PrinterProfile] = {}
    if not isinstance(block, dict):
        return out
    for name, rec in block.items():
        if not isinstance(rec, dict):
            continue
        code = str(rec.get("access_code") or rec.get("access-code") or "").strip()
        remember_secret(code)
        out[name] = PrinterProfile(
            name=name,
            ip=str(rec.get("ip") or rec.get("host") or "").strip(),
            serial=str(rec.get("serial") or "").strip(),
            access_code=code,
            model=str(rec.get("model") or "").strip(),
        )
    return out


def save_printer(profile: PrinterProfile) -> Path:
    existing = load_printers()
    existing[profile.name] = profile
    _ensure_dir()
    lines = ["# bbl printer profiles — mode 0600. Do not commit.\n"]
    for name, p in existing.items():
        lines.append(f"[printers.{name}]")
        lines.append(f'ip = "{p.ip}"')
        lines.append(f'serial = "{p.serial}"')
        lines.append(f'access_code = "{p.access_code}"')
        if p.model:
            lines.append(f'model = "{p.model}"')
        lines.append("")
    PRINTERS_TOML.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(PRINTERS_TOML, 0o600)
    remember_secret(profile.access_code)
    return PRINTERS_TOML


def resolve_identity(
    *,
    ip: str | None = None,
    serial: str | None = None,
    access_code: str | None = None,
    name: str | None = None,
    model: str | None = None,
) -> PrinterProfile:
    env_ip = os.environ.get("BAMBU_IP") or os.environ.get("BAMBU_HOST")
    env_serial = os.environ.get("BAMBU_SERIAL")
    env_code = os.environ.get("BAMBU_ACCESS_CODE")
    env_name = name or os.environ.get("BAMBU_PRINTER")
    env_model = model or os.environ.get("BAMBU_MODEL") or ""
    remember_secret(access_code or env_code)

    printers = load_printers()
    prof: PrinterProfile | None = None
    if env_name:
        prof = printers.get(env_name)
        if prof is None and env_name not in (None, ""):
            # allow using name even if only flags are set
            pass
    if prof is None and not (ip or env_ip) and len(printers) == 1:
        prof = next(iter(printers.values()))

    ip_f = ip or (prof.ip if prof else "") or env_ip or ""
    serial_f = serial or (prof.serial if prof else "") or env_serial or ""
    code_f = access_code or (prof.access_code if prof else "") or env_code or ""
    model_f = env_model or (prof.model if prof else "")
    name_f = env_name or (prof.name if prof else "default")
    remember_secret(code_f)
    if not ip_f or not serial_f or not code_f:
        missing = [k for k, v in (("ip", ip_f), ("serial", serial_f), ("access-code", code_f)) if not v]
        raise ValueError(
            "printer identity incomplete; missing "
            + ", ".join(missing)
            + ". Pass --ip --serial --access-code, set BAMBU_IP/BAMBU_SERIAL/BAMBU_ACCESS_CODE, "
            + "or `bbl device add` a named profile."
        )
    return PrinterProfile(name=name_f, ip=ip_f, serial=serial_f, access_code=code_f, model=model_f)
