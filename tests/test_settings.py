import json
import zipfile
from pathlib import Path

from bbl.keys import parse_assignment
from bbl.project import apply_overrides_to_flat, get_key, set_keys
from bbl.settings import bake_assignments, read_project_settings, schema, show_process


def _project(path: Path) -> Path:
    settings = {
        "layer_height": "0.2",
        "wall_loops": "2",
        "seam_position": "aligned",
        "filament_scarf_seam_type": ["none", "none"],
        "sparse_infill_pattern": "grid",
    }
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("3D/3dmodel.model", "<model/>")
        zf.writestr("Metadata/project_settings.config", json.dumps(settings))
    return path


def test_schema_quality_has_layer_height():
    rows = schema(group="quality")
    keys = [r["key"] for r in rows]
    assert "layer_height" in keys
    assert "initial_layer_print_height" in keys
    seam = next(r for r in rows if r["key"] == "seam_position")
    assert "rear" in seam["choices"]


def test_bake_and_show(tmp_path):
    src = _project(tmp_path / "p.3mf")
    rec = bake_assignments(src, ["layer_height=0.16", "wall_loops=3", "seam_position=rear"])
    assert rec["baked"] is True
    ps = read_project_settings(src)
    assert ps["layer_height"] == "0.16"
    assert ps["wall_loops"] == "3"
    assert ps["seam_position"] == "rear"
    shown = show_process(src, group="quality")
    layer = next(r for r in shown["settings"] if r["key"] == "layer_height")
    assert layer["value"] == "0.16"


def test_set_keys_bakes_filament_slot(tmp_path):
    src = _project(tmp_path / "p.3mf")
    rec = set_keys(src, ["filament[1].filament_scarf_seam_type=contour"])
    assert rec["baked"] is True
    ps = read_project_settings(src)
    assert ps["filament_scarf_seam_type"] == ["none", "contour"]
    got = get_key(src, "filament[1].filament_scarf_seam_type")
    assert got["ok"] is True
    assert got["value"] == "contour"


def test_bare_process_keys_do_not_pollute_machine():
    machine = {"nozzle_diameter": ["0.4", "0.4"], "layer_height": "0.2"}
    process = {"layer_height": "0.2"}
    ovs = [parse_assignment("layer_height=0.16")]
    apply_overrides_to_flat(machine, ovs, "machine")
    apply_overrides_to_flat(process, ovs, "process")
    assert machine["layer_height"] == "0.2"
    assert machine["nozzle_diameter"] == ["0.4", "0.4"]
    assert process["layer_height"] == "0.16"
