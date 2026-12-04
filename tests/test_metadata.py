import ast
from pathlib import Path


def test_python_sources_parse():
    for path in Path("custom_components/fermentation_timelapse").rglob("*.py"):
        ast.parse(path.read_text())


def test_manifest_domain():
    import json

    data = json.loads(Path("custom_components/fermentation_timelapse/manifest.json").read_text())
    assert data["domain"] == "fermentation_timelapse"


def test_original_frame_is_atomically_written_without_changing_camera_bytes(tmp_path):
    from custom_components.fermentation_timelapse.manager import Manager

    path = tmp_path / "captures" / "000001_20261125_080000.jpg"
    content = b"\xff\xd8unchanged-camera-bytes\xff\xd9"

    Manager._write_original_frame(path, content)

    assert path.read_bytes() == content
    assert list(path.parent.iterdir()) == [path]


def test_release_zip_layout():
    from zipfile import ZipFile

    archive = Path("ha-fermentation-timelapse.zip")
    assert archive.is_file()
    with ZipFile(archive) as package:
        assert package.testzip() is None
        names = set(package.namelist())
        assert "custom_components/fermentation_timelapse/manifest.json" in names
        assert "custom_components/fermentation_timelapse/www/fermentation-timelapse.js" in names
        assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
