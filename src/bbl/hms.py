"""Decode Bambu HMS attr/code pairs into wiki ids and short text.

Numeric encoding matches homeassistant-bambulab / OpenBambuAPI:
  wiki = AAAA_BBBB_CCCC_DDDD
  where attr = 0xAAAABBBB and code = 0xCCCCDDDD.
"""

from __future__ import annotations

from typing import Any

WIKI_BASE = "https://wiki.bambulab.com/en/x1/troubleshooting/hmscode/"

# High humidity is common and should not block a start.
ADVISORY_IDS = {
    "0700_2000_0002_0025",
    "0700_2300_0002_0025",
}

HUMIDITY_TEXT = "AMS humidity is high. Dry filament if prints look wet or stringy."


def is_humidity_family(hms_id: str) -> bool:
    parts = (hms_id or "").split("_")
    return len(parts) == 4 and parts[0].startswith("070") and parts[2] == "0002" and parts[3] == "0025"


def is_advisory(hms_id: str) -> bool:
    return hms_id in ADVISORY_IDS or is_humidity_family(hms_id)


# Common codes seen in the field. Unknown ids still get a wiki URL.
HMS_TEXT: dict[str, str] = {
    "0300_0100_0001_0001": "The heatbed has a problem. Check the heater and thermistor.",
    "0300_0100_0001_0002": "The heatbed temperature is abnormal.",
    "0300_0200_0001_0001": "The nozzle temperature is abnormal.",
    "0300_0200_0001_0003": "The nozzle heating timed out.",
    "0500_0100_0002_0001": "The toolhead motor is overloaded. Check for a clog or tangle.",
    "0500_0100_0003_0001": "The build plate is not placed properly.",
    "0700_2000_0002_0025": HUMIDITY_TEXT,
    "0700_2300_0002_0025": HUMIDITY_TEXT,
    "0C00_0100_0001_0001": "AI / lidar first-layer inspection reported a defect.",
    "0C00_0300_0002_0001": "First layer inspection failed. Clean the plate and re-level.",
    "0C00_0300_0003_0002": "Spaghetti / print quality inspection triggered a pause.",
    "1200_0100_0001_0001": "AMS failed to feed or change filament.",
    "1201_0100_0001_0001": "AMS filament is tangled or jammed.",
    "12FF_0100_0001_0001": "AMS RFID / filament identification failed.",
}


def wiki_id(attr: int | None, code: int | None) -> str:
    a = int(attr or 0) & 0xFFFFFFFF
    c = int(code or 0) & 0xFFFFFFFF
    return f"{(a >> 16):04X}_{(a & 0xFFFF):04X}_{(c >> 16):04X}_{(c & 0xFFFF):04X}"


def wiki_url(hms_id: str) -> str:
    return WIKI_BASE + hms_id


def decode_item(item: dict[str, Any]) -> dict[str, Any]:
    attr = item.get("attr")
    code = item.get("code")
    hid = wiki_id(attr, code)
    text = HMS_TEXT.get(hid) or (HUMIDITY_TEXT if is_humidity_family(hid) else f"HMS {hid} (see wiki)")
    return {
        "attr": attr,
        "code": code,
        "id": hid,
        "text": text,
        "wiki": wiki_url(hid),
        "advisory": is_advisory(hid),
    }


def decode_list(items: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items or []:
        if isinstance(item, dict):
            out.append(decode_item(item))
    return out


def severity(print_error: Any, hms: list[dict[str, Any]] | None) -> str:
    if print_error not in (None, 0, "0"):
        return "error"
    if hms:
        return "warning"
    return "ok"
