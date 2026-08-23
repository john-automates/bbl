from typer.testing import CliRunner

from bbl.cli import app

runner = CliRunner()


def test_help():
    r = runner.invoke(app, ["--help"])
    assert r.exit_code == 0
    assert "bbl" in r.stdout.lower() or "Usage" in r.stdout
    assert "slice" in r.stdout
    assert "device" in r.stdout


def test_version_json():
    r = runner.invoke(app, ["--json", "version"])
    assert r.exit_code == 0
    assert '"bbl"' in r.stdout
    assert r.stdout.strip().startswith("{")


def test_presets_list_help():
    r = runner.invoke(app, ["presets", "--help"])
    assert r.exit_code == 0


def test_device_help():
    r = runner.invoke(app, ["device", "--help"])
    assert r.exit_code == 0
    assert "discover" in r.stdout
    assert "summary" in r.stdout
    assert "ready" in r.stdout
    assert "match" in r.stdout


def test_doctor_help():
    r = runner.invoke(app, ["doctor", "--help"])
    assert r.exit_code == 0


def test_project_create_help_lists_multi_from():
    r = runner.invoke(app, ["project", "create", "--help"])
    assert r.exit_code == 0
    assert "--from" in r.stdout
    assert "--assemble" in r.stdout


def test_project_preview_help():
    r = runner.invoke(app, ["project", "preview", "--help"])
    assert r.exit_code == 0
    assert "--plate" in r.stdout


def test_watch_help_until():
    r = runner.invoke(app, ["device", "watch", "--help"])
    assert r.exit_code == 0
    assert "--until" in r.stdout


def test_config_help():
    r = runner.invoke(app, ["config", "--help"])
    assert r.exit_code == 0
    assert "keys" in r.stdout
    assert "show" in r.stdout


def test_check_help():
    r = runner.invoke(app, ["check", "--help"])
    assert r.exit_code == 0
    assert "watertight" in r.stdout


def test_inspect_help():
    r = runner.invoke(app, ["inspect", "--help"])
    assert r.exit_code == 0


def test_advise_defect_stringing():
    r = runner.invoke(app, ["--json", "advise", "--defect", "stringing"])
    assert r.exit_code == 0
    assert "stringing" in r.stdout.lower() or "wipe" in r.stdout


def test_print_skip_help():
    r = runner.invoke(app, ["device", "print", "skip", "--help"])
    assert r.exit_code == 0


def test_config_keys_quality():
    r = runner.invoke(app, ["--json", "config", "keys", "--group", "quality"])
    assert r.exit_code == 0
    assert "layer_height" in r.stdout
    assert "seam_position" in r.stdout
