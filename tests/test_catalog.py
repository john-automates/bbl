from bbl.catalog import build_catalog, get_key
from bbl.keys import parse_assignment


def test_catalog_has_core_keys():
    cat = build_catalog()
    assert "layer_height" in cat
    assert "nozzle_diameter" in cat
    assert "nozzle_temperature" in cat or "nozzle_temperature" in {k.lower() for k in cat}
    rec = get_key("layer_height", cat)
    assert rec is not None
    assert rec["key"] == "layer_height"


def test_parse_assignment_dotted():
    ov = parse_assignment("process.layer_height=0.16")
    assert ov.key == "layer_height"
    assert ov.value == "0.16"
    assert ov.scope == "process"
    ov = parse_assignment("filament[0].nozzle_temperature=215")
    assert ov.scope == "filament" and ov.index == 0
    ov = parse_assignment("enable_support=0")
    assert ov.scope == "unknown" and ov.key == "enable_support"
