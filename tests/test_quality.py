from pathlib import Path

from bbl.advise import advise
from bbl.gcodeinfo import _parse_gcode, inspect_project
from bbl.quality import analyze_mesh, apply_asserts, check_path
from bbl.settings import harden_project_nozzles, read_project_settings
from bbl.threemf import list_plate_objects

CUBE = Path(__file__).parent / "fixtures" / "cube.stl"


def test_cube_is_watertight():
    mesh = analyze_mesh(CUBE)
    assert mesh["ok"] is True
    assert mesh["watertight"] is True
    assert mesh["volumes"] == 1
    size = mesh["bbox"]["size"]
    assert abs(size[0] - 20) < 0.2


def test_check_cube_pass():
    rec = check_path(CUBE)
    assert rec["ok"] is True
    assert rec["score"] >= 70


def test_mesh_assert_bbox():
    rec = check_path(CUBE, bbox="20,20,20", bbox_tol=0.5, watertight=True, max_volumes=1)
    assert rec["asserts"] == []
    fails = apply_asserts(analyze_mesh(CUBE), bbox=(10, 10, 10), bbox_tol=0.2)
    assert fails


def test_advise_first_layer_hms():
    rec = advise(hms=[{"id": "0C00_0300_0002_0001", "text": "First layer inspection failed"}])
    assert rec["hits"]
    assert any(a.startswith("initial_layer_speed=") for a in rec["assignments"])


def test_parse_gcode_layers():
    text = ";LAYER:0\nG1 X1 Y1 E1\n;LAYER:1\nG1 Z0.4\nG1 X2 E2\n"
    rec = _parse_gcode(text)
    assert rec["layers"] >= 2
    assert rec["max_z_mm"] == 0.4


def test_inspect_unsliced(tmp_path):
    import json
    import zipfile

    p = tmp_path / "empty.3mf"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("3D/3dmodel.model", "<model/>")
        zf.writestr("Metadata/project_settings.config", json.dumps({"layer_height": "0.2"}))
    rec = inspect_project(p)
    assert rec["ok"] is False
    assert rec["sliced"] is False


def test_harden_project_nozzles(tmp_path):
    import json
    import zipfile

    p = tmp_path / "n.3mf"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("3D/3dmodel.model", "<model/>")
        zf.writestr(
            "Metadata/project_settings.config",
            json.dumps({"nozzle_diameter": ["0.4", "0.4"]}),
        )
    rec = harden_project_nozzles(p)
    assert rec["ok"] is True
    ps = read_project_settings(p)
    assert ps["nozzle_volume_type"] == ["Standard", "Standard"]
    assert ps["filament_map"] == ["1"]


def test_list_plate_objects(tmp_path):
    import zipfile

    p = tmp_path / "o.3mf"
    settings = """<?xml version="1.0"?>
<config>
  <object id="2">
    <metadata key="name" value="body.stl"/>
  </object>
</config>
"""
    model = """<?xml version="1.0"?>
<model>
  <build>
    <item objectid="2"/>
  </build>
</model>
"""
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("3D/3dmodel.model", model)
        zf.writestr("Metadata/model_settings.config", settings)
    rec = list_plate_objects(p)
    assert rec["objects"][0]["name"] == "body.stl"
    assert rec["build_items"] == [2]
