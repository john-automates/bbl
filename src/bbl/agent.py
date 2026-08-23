"""Compact agent-facing payloads: summary line + suggested next commands."""

from __future__ import annotations

from typing import Any


def attach(data: dict[str, Any], *, summary: str | None = None, next_cmds: list[str] | None = None) -> dict[str, Any]:
    if summary:
        data["summary"] = summary
    if next_cmds is not None:
        data["next"] = next_cmds
    return data


def next_after_summary(state: str, *, ready: bool | None = None) -> list[str]:
    s = (state or "").upper()
    if s == "RUNNING":
        return ["bbl --json device watch --until done", "bbl --json device camera snap -o snap.jpg"]
    if s == "PAUSE":
        return ["bbl --json device print resume --confirm", "bbl --json device hms"]
    if s in ("FAILED",):
        return ["bbl --json device hms", "bbl --json device camera snap -o snap.jpg"]
    if ready is False:
        return ["bbl --json device ready PROJECT.gcode.3mf"]
    return ["bbl --json device ready PROJECT.gcode.3mf", "bbl --json device match PROJECT.gcode.3mf"]


def next_after_create(output: str) -> list[str]:
    return [
        f"bbl --json check {output}",
        f"bbl --json config show {output} --group quality",
        f"bbl --json slice {output}",
        f"bbl --json project preview {output} -o plate.png",
    ]


def next_after_check(path: str, ok: bool) -> list[str]:
    if not ok:
        return [f"bbl --json advise {path}", f"bbl --json mesh assert {path} --watertight"]
    return [f"bbl --json slice {path}", f"bbl --json inspect {path}"]


def next_after_inspect(path: str, ok: bool) -> list[str]:
    if not ok:
        return [f"bbl --json slice {path}", f"bbl --json advise {path}"]
    return [f"bbl --json device match {path}", f"bbl --json device ready {path}"]


def next_after_set(project: str) -> list[str]:
    return [f"bbl --json config show {project}", f"bbl --json slice {project}"]


def next_after_slice(output: str) -> list[str]:
    return [
        f"bbl --json estimate {output}",
        f"bbl --json device match {output}",
        f"bbl --json device ready {output}",
    ]


def next_after_ready(ready: bool, project: str | None) -> list[str]:
    if ready and project:
        return [f"bbl --json device print start {project} --use-ams --confirm"]
    if project:
        return [f"bbl --json device match {project}", "bbl --json device summary"]
    return ["bbl --json device summary"]
