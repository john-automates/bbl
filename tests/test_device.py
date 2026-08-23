from bbl.device import (
    fmt_hms,
    payload_gcode_line,
    payload_ledctrl,
    payload_pause,
    payload_project_file,
    payload_pushall,
    project_file_url,
    require_confirm,
)
import pytest


def test_pushall_payload():
    p = payload_pushall()
    assert p["pushing"]["command"] == "pushall"


def test_pause_payload():
    p = payload_pause()
    assert p["print"]["command"] == "pause"


def test_gcode_payload():
    p = payload_gcode_line("G28")
    assert p["print"]["command"] == "gcode_line"
    assert "G28" in p["print"]["param"]


def test_led_payload():
    p = payload_ledctrl("on")
    assert p["system"]["command"] == "ledctrl"
    assert p["system"]["led_mode"] == "on"
    assert p["system"]["led_node"] == "chamber_light"


def test_project_file_payload_p1s():
    p = payload_project_file("job.gcode.3mf", plate=1, use_ams=True, ams_mapping=[0], model="P1S")
    assert p["print"]["command"] == "project_file"
    assert p["print"]["param"] == "Metadata/plate_1.gcode"
    assert p["print"]["url"].startswith("file:///sdcard/")
    assert p["print"]["project_id"] == "0"
    assert p["print"]["use_ams"] is True


def test_project_file_url_h2d():
    assert project_file_url("model/job.gcode.3mf", model="H2D").startswith("ftp:///")


def test_confirm_required():
    with pytest.raises(SystemExit):
        require_confirm(False, "print start")
    require_confirm(True, "print start")


def test_fmt_hms_decodes():
    text = fmt_hms({"print_error": 0, "hms": [{"attr": 0x07002000, "code": 0x00020025}]})
    assert "0700_2000_0002_0025" in text
    assert "humidity" in text.lower()
