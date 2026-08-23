from bbl.inspect import assess_ready, build_summary, color_distance, match_ams, parse_ams_trays


def _print_state():
    return {
        "gcode_state": "IDLE",
        "mc_percent": 0,
        "mc_remaining_time": 0,
        "layer_num": 0,
        "total_layer_num": 0,
        "subtask_name": "",
        "print_error": 0,
        "hms": [],
        "bed_temper": 25,
        "bed_target_temper": 0,
        "nozzle_temper": 25,
        "nozzle_target_temper": 0,
        "ams": {
            "tray_now": "0",
            "ams": [
                {
                    "id": "0",
                    "humidity": "2",
                    "temp": "28.6",
                    "tray": [
                        {
                            "id": "0",
                            "tray_type": "PLA",
                            "tray_color": "0A2989FF",
                            "tray_sub_brands": "PLA Basic",
                            "remain": 71,
                            "tray_weight": "1000",
                        },
                        {
                            "id": "3",
                            "tray_type": "PLA",
                            "tray_color": "C12E1FFF",
                            "tray_sub_brands": "PLA Basic",
                            "remain": 81,
                            "tray_weight": "1000",
                        },
                    ],
                }
            ],
        },
    }


def test_parse_ams_trays():
    trays = parse_ams_trays(_print_state())
    assert len(trays) == 2
    assert trays[0]["color_name"] == "navy"
    assert trays[1]["index"] == 3
    assert trays[0]["remain_g"] == 710.0


def test_color_distance():
    assert color_distance("C12E1FFF", "C12E1F") < 1
    assert color_distance("C12E1F", "00AE42") > 50


def test_match_red_to_slot_3(tmp_path, monkeypatch):
    from bbl import inspect as insp

    monkeypatch.setattr(
        insp,
        "parse_project_filaments",
        lambda project: [{"index": 0, "name": "red", "color": "C12E1FFF", "type": "PLA", "used_g": 20}],
    )
    rec = match_ams(_print_state(), tmp_path / "missing.3mf")
    assert rec["ok"] is True
    assert rec["mapping"] == [3]


def test_match_yellow_fails(monkeypatch, tmp_path):
    from bbl import inspect as insp

    monkeypatch.setattr(
        insp,
        "parse_project_filaments",
        lambda project: [{"index": 0, "name": "yellow", "color": "FFFF00", "type": "PLA", "used_g": 10}],
    )
    rec = match_ams(_print_state(), tmp_path / "x.3mf")
    assert rec["ok"] is False
    assert rec["mapping"] == [-1]


def test_summary_idle():
    rec = build_summary(_print_state(), {"module": [{"name": "ota", "product_name": "Bambu Lab H2C", "sw_ver": "01.02.00.00"}]})
    assert rec["state"] == "IDLE"
    assert rec["safe_to_start"] is True
    assert "H2C" in rec["summary"]


def test_ready_busy():
    st = _print_state()
    st["gcode_state"] = "RUNNING"
    st["subtask_name"] = "joke_box_parts"
    rec = assess_ready(st, skip_ams=True)
    assert rec["ready"] is False
    assert any("RUNNING" in r for r in rec["reasons"])


def test_ready_humidity_is_advisory():
    st = _print_state()
    st["hms"] = [{"attr": 117449472, "code": 131109}]
    rec = assess_ready(st, skip_ams=True)
    assert rec["ready"] is True
    assert rec["device"]["safe_to_start"] is True
    assert any("advisory" in r.lower() for r in rec["reasons"])


def test_find_discover_for_serial():
    from bbl.inspect import find_discover_for_serial

    found = [
        {"serial": "AAA", "ip": "1.1.1.1", "connect": "cloud"},
        {"serial": "31B8AP652100050", "ip": "192.168.2.144", "connect": "lan"},
    ]
    rec = find_discover_for_serial("31B8AP652100050", found)
    assert rec is not None
    assert rec["connect"] == "lan"
    assert find_discover_for_serial("missing", found) is None
