"""Resolve and invoke the official Bambu Studio binary."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from bbl.output import log, vlog

DEFAULT_APPIMAGE = Path("/home/box/opt/BambuStudio/bambu-studio")
DEFAULT_EXTRACTED = Path("/home/box/opt/BambuStudio/squashfs-root")
DEFAULT_PROFILES = DEFAULT_EXTRACTED / "resources" / "profiles"

# Official CLI error strings from BambuStudio.cpp cli_errors (research).
CLI_ERRORS: dict[str, str] = {
    "CLI_SUCCESS": "Success.",
    "CLI_ENVIRONMENT_ERROR": "Failed setting up server environment.",
    "CLI_INVALID_PARAMS": "Invalid parameters to the slicer.",
    "CLI_FILE_NOTFOUND": "The input files to the slicer are not found.",
    "CLI_FILELIST_INVALID_ORDER": (
        "File list order to the slicer is invalid. Please make sure the 3mf in the first place."
    ),
    "CLI_CONFIG_FILE_ERROR": "The input preset file is invalid and can not be parsed.",
    "CLI_DATA_FILE_ERROR": "The input model file to the slicer can not be parsed.",
    "CLI_POSTPROCESS_NOT_SUPPORTED": "post_process is not supported under CLI.",
    "CLI_FILE_VERSION_NOT_SUPPORTED": (
        "Unsupported 3MF version. Please make sure the 3MF file was created with the official "
        "version of Bambu Studio, not a beta version."
    ),
    "CLI_3MF_FEATURE_NOT_SUPPORTED": (
        "Unsupported features were found in this 3MF file. These features are still in an "
        "experimental stage."
    ),
    "CLI_NO_SUITABLE_OBJECTS": "One of the plate is empty or has no object fully inside it.",
    "CLI_FILAMENTS_DIFFERENT_TEMP": "The temperature difference of the filaments used is too large.",
    "CLI_GCODE_PATH_CONFLICTS": "G-code conflicts detected after slicing.",
}

ERROR_STRING_TO_CODE = {v: k for k, v in CLI_ERRORS.items()}


def resolve_studio() -> Path:
    env = os.environ.get("BBL_STUDIO") or os.environ.get("BAMBU_STUDIO")
    if env:
        p = Path(env).expanduser()
        if p.exists():
            return p.resolve()
        raise FileNotFoundError(f"BBL_STUDIO={env} does not exist")

    if DEFAULT_APPIMAGE.exists():
        return DEFAULT_APPIMAGE.resolve()

    wrapper = shutil.which("bambu-studio-cli")
    if wrapper:
        return Path(wrapper).resolve()

    extracted = DEFAULT_EXTRACTED / "AppRun"
    if extracted.exists():
        return extracted.resolve()

    which = shutil.which("bambu-studio")
    if which:
        return Path(which).resolve()

    for mac in (
        Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"),
        Path.home() / "Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
    ):
        if mac.exists():
            return mac.resolve()

    raise FileNotFoundError(
        "Official Bambu Studio binary not found. Set BBL_STUDIO or install the AppImage / BambuStudio.app."
    )


def resolve_profiles_root() -> Path:
    env = os.environ.get("BBL_PROFILES_ROOT") or os.environ.get("BAMBU_PROFILES_ROOT")
    if env:
        p = Path(env).expanduser()
        if (p / "BBL" / "machine").is_dir():
            return p.resolve()
        if (p / "machine").is_dir() and p.name == "BBL":
            return p.parent.resolve()
        raise FileNotFoundError(f"profiles root {p} does not contain BBL/machine")

    if (DEFAULT_PROFILES / "BBL" / "machine").is_dir():
        return DEFAULT_PROFILES.resolve()

    studio = resolve_studio()
    # AppImage extract next to the binary
    guess = studio.parent / "squashfs-root" / "resources" / "profiles"
    if (guess / "BBL" / "machine").is_dir():
        return guess.resolve()
    # macOS app bundle + Studio user data
    mac_app = studio.parent.parent / "Resources" / "profiles"
    if (mac_app / "BBL" / "machine").is_dir():
        return mac_app.resolve()
    mac_user = Path.home() / "Library/Application Support/BambuStudio/system"
    if (mac_user / "BBL" / "machine").is_dir():
        return mac_user.resolve()
    raise FileNotFoundError("Could not locate resources/profiles/BBL")


def _needs_xvfb(binary: Path) -> bool:
    if os.environ.get("BBL_NO_XVFB") == "1":
        return False
    if binary.name == "bambu-studio-cli":
        return False  # wrapper already runs xvfb-run
    if sys.platform == "darwin" or ".app/Contents/MacOS" in str(binary):
        return False
    return True


def build_studio_argv(binary: Path, args: list[str]) -> list[str]:
    argv = [str(binary), *args]
    if _needs_xvfb(binary) and shutil.which("xvfb-run"):
        argv = ["xvfb-run", "-a", *argv]
    return argv


def parse_result_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def map_cli_error(result: dict[str, Any] | None, returncode: int) -> tuple[str, str]:
    """Return (symbolic_code, message)."""
    if result:
        err = str(result.get("error_string") or "")
        rc = result.get("return_code")
        if err:
            for key, msg in CLI_ERRORS.items():
                if err.startswith(msg.rstrip(".")) or msg.startswith(err.rstrip(".")):
                    return key, err
            return f"CLI_RETURN_{rc}", err
        if rc not in (None, 0):
            return f"CLI_RETURN_{rc}", f"slicer return_code={rc}"
    if returncode == 0:
        return "CLI_SUCCESS", "Success."
    if returncode == 139:
        return "CLI_SEGFAULT", "Official slicer crashed (SIGSEGV). Flattened settings may be incomplete."
    return f"EXIT_{returncode}", f"Official slicer exited {returncode}"


def run_studio(
    args: list[str],
    *,
    cwd: Path,
    timeout: float = 600.0,
    capture: bool = True,
) -> dict[str, Any]:
    """Run official bambu-studio. Never pass --datadir. Isolate cwd."""
    binary = resolve_studio()
    argv = build_studio_argv(binary, args)
    if any(a == "--datadir" or a.startswith("--datadir=") for a in args):
        raise ValueError("Bambu Studio --datadir must not be passed (unsupported / Printago)")

    env = os.environ.copy()
    env["GDK_BACKEND"] = "x11"
    env["SDL_VIDEODRIVER"] = "x11"
    env.pop("WAYLAND_DISPLAY", None)
    xdg = env.get("XDG_RUNTIME_DIR") or f"/tmp/xdg-runtime-{os.getuid()}"
    Path(xdg).mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(xdg, 0o700)
    except OSError:
        pass
    env["XDG_RUNTIME_DIR"] = xdg
    vlog("studio argv: " + " ".join(argv))
    t0 = time.time()
    proc = subprocess.run(
        argv,
        cwd=str(cwd),
        capture_output=capture,
        text=True,
        timeout=timeout,
        check=False,
        env=env,
    )
    elapsed = time.time() - t0
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""

    result = parse_result_json(cwd / "result.json")
    if result is None:
        # slicer may write under --outputdir
        for p in cwd.rglob("result.json"):
            result = parse_result_json(p)
            if result:
                break

    code, message = map_cli_error(result, proc.returncode)
    ok = proc.returncode == 0 and (result is None or result.get("return_code", 0) == 0)
    if result and result.get("return_code") not in (None, 0):
        ok = False

    if not ok:
        log(f"slicer failed ({code}): {message}")
        if stdout.strip():
            log(stdout[-4000:])
        if stderr.strip():
            log(stderr[-4000:])

    return {
        "ok": ok,
        "returncode": proc.returncode,
        "cli_code": code,
        "message": message,
        "argv": argv,
        "stdout": stdout,
        "stderr": stderr,
        "result": result,
        "elapsed_s": round(elapsed, 3),
        "binary": str(binary),
    }


def studio_help_raw() -> str:
    binary = resolve_studio()
    argv = build_studio_argv(binary, ["--help"])
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)
    text = (proc.stdout or "") + (proc.stderr or "")
    return text
