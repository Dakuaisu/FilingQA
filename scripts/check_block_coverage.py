"""Report non-space normalized characters after the first Item owned by no block.

python -m scripts.check_block_coverage DATA_DIR/raw [--manifest PATH]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from api.parse.ixbrl import ExtractedDocument, extract
from api.parse.sections import detect_sections
from api.parse.validate import parser_version
from scripts.write_freeze import FREEZE_FILE


def uncovered(doc: ExtractedDocument, after: int) -> int:
    pos, missing = after, 0
    for block in sorted(doc.blocks, key=lambda b: b.char_start):
        missing += sum(not c.isspace() for c in doc.text[pos : block.char_start])
        pos = max(pos, block.char_end)
    return missing + sum(not c.isspace() for c in doc.text[pos:])


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("raw_dir", type=Path)
    cli.add_argument("--manifest", type=Path, default=FREEZE_FILE)
    args = cli.parse_args()
    record = yaml.safe_load(args.manifest.read_text(encoding="utf-8"))
    if parser_version() != record["parser_version"]:
        raise SystemExit("parser version does not match the freeze")
    total, files, failures = 0, 0, 0
    for filing in record["filings"]:
        if filing["status"] != "parsed":
            continue
        accession = filing["accession"]
        paths = sorted(args.raw_dir.glob(f"*/{accession}.*"))
        if len(paths) != 1:
            failures += 1
            print(f"{accession}: expected one local raw document, found {len(paths)}")
            continue
        doc = extract(paths[0].read_bytes())
        sections = detect_sections(doc, filing["form"])
        if not sections or doc.text_sha256 != filing["text_sha256"]:
            failures += 1
            print(f"{accession}: cannot measure; normalized hash or Item detection differs")
            continue
        count = uncovered(doc, sections[0].char_start)
        print(f"{accession}: {count} uncovered characters")
        files += 1
        total += count
    print(f"total: {total} uncovered characters across {files} filings; unavailable: {failures}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
