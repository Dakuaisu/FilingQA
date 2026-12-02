"""Corpus snapshot (F-135): restore refuses an archive whose sha256 is not recorded."""

from __future__ import annotations

import hashlib
import subprocess
import sys

import pytest
import yaml

import scripts.corpus_snapshot as cs


def test_restore_refuses_a_different_archive(tmp_path, monkeypatch):
    archive = tmp_path / "corpus_snapshot.dump"
    archive.write_bytes(b"not the frozen corpus")
    freeze = tmp_path / "freeze.yaml"
    freeze.write_text(
        "parser_version: p\nchunker_version: c\nsnapshot:\n  sha256: " + "0" * 64 + "\n"
    )
    monkeypatch.setattr(cs, "FREEZE_FILE", freeze)
    ran = []
    monkeypatch.setattr(cs.subprocess, "run", lambda *a, **k: ran.append(a))
    assert cs.restore(archive) == 1 and ran == []
    assert cs.sha256(archive) == hashlib.sha256(b"not the frozen corpus").hexdigest()


def test_tools_run_through_pg_exec(monkeypatch):
    monkeypatch.setenv("PG_EXEC", "docker exec -i abc")
    monkeypatch.setenv("PG_DB", "scratch")
    assert cs.pg("pg_restore", "--data-only") == [
        "docker",
        "exec",
        "-i",
        "abc",
        "pg_restore",
        "-U",
        "filingqa",
        "-d",
        "scratch",
        "--data-only",
    ]


def test_alternate_dump_keeps_canonical_manifest_unchanged(tmp_path, monkeypatch):
    canonical = tmp_path / "canonical.yaml"
    canonical.write_text(
        "parser_version: parser\nchunker_version: chunker\nsnapshot:\n  sha256: old\n"
    )
    original = canonical.read_bytes()
    alternate = tmp_path / "alternate.yaml"
    archive = tmp_path / "alternate.dump"
    monkeypatch.setattr(cs, "FREEZE_FILE", canonical)

    def run(args, **kwargs):
        if "pg_dump" in args:
            kwargs["stdout"].write(b"dump bytes")
        if cs.COUNT_ROWS in args:
            return subprocess.CompletedProcess(args, 0, stdout="8|96|5|10|20\n")
        return subprocess.CompletedProcess(args, 0, stdout="123456789\n")

    monkeypatch.setattr(cs.subprocess, "run", run)
    cs.dump(archive, alternate)

    record = yaml.safe_load(alternate.read_text())
    assert canonical.read_bytes() == original
    assert record["snapshot"]["sha256"] == hashlib.sha256(b"dump bytes").hexdigest()
    assert record["snapshot"]["parser_version"] == "parser"
    assert record["snapshot"]["source_system_identifier"] == "123456789"
    assert record["snapshot"]["row_counts"]["xbrl_spans"] == 20


def test_restore_refuses_bad_digest_from_alternate_before_commands(tmp_path, monkeypatch):
    archive = tmp_path / "bad.dump"
    archive.write_bytes(b"wrong")
    alternate = tmp_path / "alternate.yaml"
    alternate.write_text("snapshot:\n  sha256: " + "0" * 64 + "\n")
    monkeypatch.setattr(cs.subprocess, "run", lambda *a, **k: pytest.fail("must not write"))
    assert cs.restore(archive, alternate) == 1


def test_pguser_override_preserves_default(monkeypatch):
    monkeypatch.delenv("PGUSER", raising=False)
    assert cs.pg("psql")[-3:] == ["filingqa", "-d", "filingqa"]
    monkeypatch.setenv("PGUSER", "rebuilder")
    assert cs.pg("psql")[-3:] == ["rebuilder", "-d", "filingqa"]


def test_default_dump_refuses_to_overwrite_the_canonical_snapshot(tmp_path, monkeypatch):
    canonical = tmp_path / "canonical.yaml"
    canonical.write_text("parser_version: p\nchunker_version: c\nsnapshot:\n  sha256: old\n")
    archive = tmp_path / "archive.dump"
    monkeypatch.setattr(cs, "FREEZE_FILE", canonical)

    monkeypatch.setattr(cs.subprocess, "run", lambda *a, **kw: pytest.fail("pg_dump invoked"))
    with pytest.raises(SystemExit, match="snapshot already exists"):
        cs.dump(archive)
    assert not archive.exists()
    assert yaml.safe_load(canonical.read_text())["snapshot"]["sha256"] == "old"


def test_snapshot_mode_detects_empty_facts_and_bad_links(tmp_path, monkeypatch, capsys):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from scripts import verify_freeze as vf

    freeze = tmp_path / "freeze.yaml"
    freeze.write_text("parser_version: parser\nchunker_version: chunker\nfilings:\n"
                      "- {accession: frozen, status: parsed}\n")  # fmt: skip
    manifest = tmp_path / "snapshot.yaml"
    manifest.write_text(yaml.safe_dump({"snapshot": {"row_counts": dict.fromkeys(cs.TABLES, 1)}}))
    monkeypatch.setattr(vf, "FREEZE_FILE", freeze)
    monkeypatch.setattr(vf, "parser_version", lambda: "parser")
    monkeypatch.setattr(vf, "chunker_version", lambda: "chunker")
    monkeypatch.setattr(sys, "argv", ["verify_freeze", "--snapshot", "--manifest", str(manifest)])

    def execute(sql, *args):
        if sql == cs.COUNT_ROWS:
            return SimpleNamespace(fetchone=lambda: (1, 1, 1, 0, 1))
        if "s.chunk_id IS NULL" in sql:
            return SimpleNamespace(fetchone=lambda: (1, 1))
        if "parse_status" in sql:
            return SimpleNamespace(fetchall=lambda: [("frozen", "parsed"), ("other", "parsed")])
        if "embedding IS NULL" in sql:
            return SimpleNamespace(fetchone=lambda: (0,))
        assert "LEFT JOIN chunks" in sql
        return SimpleNamespace(fetchall=lambda: [("frozen", 1, 0)])

    monkeypatch.setattr(vf, "connect", lambda: nullcontext(SimpleNamespace(execute=execute)))
    assert vf.main() == 1
    text = capsys.readouterr().out
    for issue in ("xbrl_facts: 0 rows", "covering chunks have no chunk_id", "outside the freeze"):
        assert issue in text


def test_cli_restore_uses_explicit_manifest_before_database_access(tmp_path):
    archive = tmp_path / "archive.dump"
    archive.write_bytes(b"bad")
    alternate = tmp_path / "alternate.yaml"
    alternate.write_text("snapshot:\n  sha256: " + "0" * 64 + "\n")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.corpus_snapshot",
            "restore",
            str(archive),
            "--manifest",
            str(alternate),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "refusing" in result.stderr
