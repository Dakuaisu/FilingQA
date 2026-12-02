import sys
from pathlib import Path

import pytest
import yaml

from api.parse.ixbrl import extract
from api.parse.validate import parser_version
from scripts import check_block_coverage


def test_reports_gap_in_verified_local_text_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = b"""<html xmlns="http://www.w3.org/1999/xhtml"><body>
      <p>Preface.</p><p>Item 1. Business</p>
      <div>Before. <div>Nested paragraph.</div> After.</div>
      </body></html>"""
    filings = tmp_path / "raw" / "1"
    filings.mkdir(parents=True)
    (filings / "synthetic.htm").write_bytes(raw)
    manifest = tmp_path / "freeze.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "parser_version": parser_version(),
                "filings": [
                    {
                        "accession": "synthetic",
                        "form": "10-K",
                        "status": "parsed",
                        "text_sha256": extract(raw).text_sha256,
                    }
                ],
            }
        )
    )
    monkeypatch.setattr(sys, "argv", ["audit", str(filings.parent), "--manifest", str(manifest)])

    assert check_block_coverage.main() == 0
    assert "synthetic: 13 uncovered characters" in capsys.readouterr().out
