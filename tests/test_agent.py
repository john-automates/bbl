from bbl.agent import next_after_check, next_after_create, next_after_ready, next_after_slice, next_after_summary


def test_next_after_create():
    nxt = next_after_create("p.3mf")
    assert any(cmd.startswith("bbl --json slice ") for cmd in nxt)
    assert any("config show" in cmd for cmd in nxt)
    assert any("check " in cmd for cmd in nxt)


def test_next_after_check_fail_advises():
    nxt = next_after_check("p.stl", False)
    assert any("advise" in cmd for cmd in nxt)


def test_next_after_slice_uses_device_match():
    nxt = next_after_slice("p.gcode.3mf")
    assert any(cmd.startswith("bbl --json device match ") for cmd in nxt)
    assert not any("ams match" in cmd for cmd in nxt)


def test_next_after_ready():
    assert "print start" in next_after_ready(True, "p.gcode.3mf")[0]
    assert next_after_ready(False, "p.gcode.3mf")[0].startswith("bbl --json device match ")


def test_next_after_summary_running():
    assert "watch --until done" in next_after_summary("RUNNING")[0]
