import zipfile
from pathlib import Path

from bbl.threemf import assemble_objects, extract_plate_preview


def _minimal_3mf(path: Path) -> Path:
    model = """<?xml version="1.0" encoding="UTF-8"?>
<model>
 <resources>
  <object id="2" type="model">
   <components>
    <component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>
   </components>
  </object>
  <object id="4" type="model">
   <components>
    <component p:path="/3D/Objects/object_2.model" objectid="3" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>
   </components>
  </object>
 </resources>
 <build>
  <item objectid="2" transform="1 0 0 0 1 0 0 0 1 0 0 0" printable="1"/>
  <item objectid="4" transform="1 0 0 0 1 0 0 0 1 10 0 0" printable="1"/>
 </build>
</model>
"""
    settings = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="2">
    <part id="1" subtype="normal_part">
      <metadata key="name" value="a.stl"/>
    </part>
  </object>
  <object id="4">
    <part id="3" subtype="normal_part">
      <metadata key="name" value="b.stl"/>
    </part>
  </object>
  <plate>
    <model_instance>
      <metadata key="object_id" value="2"/>
    </model_instance>
    <model_instance>
      <metadata key="object_id" value="4"/>
    </model_instance>
  </plate>
</config>
"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("3D/3dmodel.model", model)
        zf.writestr("Metadata/model_settings.config", settings)
        zf.writestr("Metadata/plate_1.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        zf.writestr("3D/Objects/object_1.model", "<model/>")
        zf.writestr("3D/Objects/object_2.model", "<model/>")
    return path


def test_extract_preview(tmp_path):
    src = _minimal_3mf(tmp_path / "p.3mf")
    dest = tmp_path / "plate.png"
    rec = extract_plate_preview(src, dest)
    assert dest.is_file()
    assert rec["source"] == "Metadata/plate_1.png"


def test_assemble_two_objects(tmp_path):
    src = _minimal_3mf(tmp_path / "p.3mf")
    rec = assemble_objects(src, [[0, 1]])
    assert rec["ok"] is True
    assert rec["merged"] == 1
    with zipfile.ZipFile(src) as zf:
        model = zf.read("3D/3dmodel.model").decode()
        settings = zf.read("Metadata/model_settings.config").decode()
    assert 'object id="4"' not in model
    assert 'objectid="4"' not in model
    assert model.count("<component ") == 2
    assert 'object id="4"' not in settings
    assert settings.count("<part ") == 2
