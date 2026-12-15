import json
import zipfile

import pytest

from app.federation_export import export_snapshot


def test_export_creates_manifest_and_data_only_zip(tmp_path):
    genome = tmp_path / "genome.json"
    memory = tmp_path / "memory.json"
    genome.write_text(json.dumps({"generation": 26}), encoding="utf-8")
    memory.write_text(json.dumps({"memories": ["one"]}), encoding="utf-8")

    result = export_snapshot(genome, memory, tmp_path / "out",
                             "eva_0123456789abcdef", "26", "mem-42")

    manifest = json.loads((tmp_path / "out" / "eva-state-snapshot-manifest.json").read_text())
    assert manifest == result["manifest_fields"]
    with zipfile.ZipFile(result["artifact"]) as archive:
        assert sorted(archive.namelist()) == ["genome.json", "memory.json"]
        assert json.loads(archive.read("genome.json")) == {"generation": 26}


def test_export_requires_at_least_one_state_file(tmp_path):
    with pytest.raises(ValueError, match="at least one"):
        export_snapshot(None, None, tmp_path / "out", "eva_0123456789abcdef", "26", "mem-42")


def test_export_rejects_invalid_json(tmp_path):
    genome = tmp_path / "genome.json"
    genome.write_text("not-json", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        export_snapshot(genome, None, tmp_path / "out", "eva_0123456789abcdef", "26", "mem-42")
