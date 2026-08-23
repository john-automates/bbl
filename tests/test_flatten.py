from pathlib import Path

from bbl.presets import build_index, flatten_name, prepare_for_cli, resolve_preset


def test_flatten_p1s_machine_has_nozzle_and_area():
    idx = build_index()
    rec = resolve_preset("Bambu Lab P1S 0.4 nozzle", idx, kind="machine")
    flat = flatten_name(rec.name, idx)
    assert "nozzle_diameter" in flat
    assert flat["nozzle_diameter"] == ["0.4"] or "0.4" in str(flat["nozzle_diameter"])
    assert "printable_area" in flat
    assert "printable_height" in flat
    assert "machine_start_gcode" in flat
    assert "inherits" not in flat or flat.get("inherits") != "fdm_bbl_3dp_001_common"
    cli = prepare_for_cli(flat, "machine", rec.name, machine_leaf=rec.name, index=idx)
    assert "nozzle_volume_type" in cli
    assert cli["from"] == "User"
    assert "include" not in cli


def test_flatten_process_x1c_has_layer_height():
    idx = build_index()
    rec = resolve_preset("0.20mm Standard @BBL P1S", idx, kind="process", machine="Bambu Lab P1S 0.4 nozzle")
    assert rec.name == "0.20mm Standard @BBL X1C"
    flat = flatten_name(rec.name, idx)
    assert "layer_height" in flat
    assert str(flat["layer_height"]) in ("0.2", "0.20")
    assert "enable_support" in flat


def test_flatten_filament_pla_basic():
    idx = build_index()
    rec = resolve_preset("Bambu PLA Basic @BBL P1S", idx, kind="filament", machine="Bambu Lab P1S 0.4 nozzle")
    assert "0.4" in rec.name or rec.name.endswith("@BBL P1S")
    flat = flatten_name(rec.name, idx)
    assert "nozzle_temperature" in flat
    assert "filament_type" in flat or "filament_density" in flat


def test_flatten_file_machine(tmp_path: Path):
    from bbl.presets import flatten_file, resolve_profiles_root

    src = resolve_profiles_root() / "BBL" / "machine" / "Bambu Lab P1S 0.4 nozzle.json"
    flat = flatten_file(src)
    assert flat["printer_model"] == "Bambu Lab P1S"
    assert "printable_area" in flat
