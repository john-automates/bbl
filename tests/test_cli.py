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
