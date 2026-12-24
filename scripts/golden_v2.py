"""Build golden_v2: golden_v1 with the answers the filings contradict corrected (F-155).

python -m scripts.golden_v2           # dry run: print each change
python -m scripts.golden_v2 --write   # write the dataset and manifest; never overwrites

eval/review/corrections_v2.yaml gives each correction, its reason and the XBRL tag it was
checked against. Every other item is copied with only `dataset_version` changed. golden_v1
stays as it is, because published runs pin its SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter

import yaml

from api.config import REPO_ROOT, repo_relative
from eval.generate.schema import validate_item
from eval.golden_policy import GOLDEN_V1_SHA256
from scripts.freeze_golden import write_outputs

V1 = REPO_ROOT / "eval" / "datasets" / "golden_v1.jsonl"
CORRECTIONS = REPO_ROOT / "eval" / "review" / "corrections_v2.yaml"
DATASET = REPO_ROOT / "eval" / "datasets" / "golden_v2.jsonl"
MANIFEST = REPO_ROOT / "eval" / "datasets" / "golden_v2_manifest.json"


def correct(items: list[dict], corrections: list[dict]) -> list[dict]:
    """`items` as golden_v2. `was` must match the answer being replaced, so a correction
    cannot be applied to the wrong item or applied twice."""
    by_id = {c["item_id"]: c for c in corrections}
    if unknown := by_id.keys() - {i["item_id"] for i in items}:
        raise ValueError(f"corrections name unknown items: {sorted(unknown)}")
    out = []
    for item in items:
        new = {**item, "dataset_version": "golden_v2"}
        if c := by_id.get(item["item_id"]):
            if item["reference_answer"] != c["was"]:
                raise ValueError(f"{item['item_id']}: answer is not {c['was']!r}")
            sets = c["gold_evidence_sets"]
            new |= {
                "reference_answer": c["reference_answer"],
                "gold_evidence_sets": sets,
                "gold_accessions": sorted({cid.split(":", 1)[0] for s in sets for cid in s}),
                "reviewed_by_human": False,
            }
        if errors := validate_item(new):
            raise ValueError(f"{item['item_id']}: {errors}")
        out.append(new)
    return out


def build() -> tuple[bytes, bytes]:
    """(dataset, manifest) as bytes."""
    source, notes = V1.read_bytes(), CORRECTIONS.read_bytes()
    if hashlib.sha256(source).hexdigest() != GOLDEN_V1_SHA256:
        raise ValueError("golden_v1.jsonl is not the frozen file")
    corrections = yaml.safe_load(notes)["corrections"]
    items = correct([json.loads(x) for x in source.decode().split("\n") if x], corrections)
    dataset = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode()
    manifest = {
        "dataset_version": "golden_v2",
        "selection_rule": "Every golden_v1 item, with the listed answers corrected",
        "corrected_items": [c["item_id"] for c in corrections],
        "input_sha256": {
            repo_relative(V1): GOLDEN_V1_SHA256,
            repo_relative(CORRECTIONS): hashlib.sha256(notes).hexdigest(),
        },
        "sha256": hashlib.sha256(dataset).hexdigest(),
        "item_count": len(items),
        "counts_by_source": dict(sorted(Counter(i["source"] for i in items).items())),
        "counts_by_type": dict(sorted(Counter(i["question_type"] for i in items).items())),
    }
    return dataset, (json.dumps(manifest, indent=2) + "\n").encode()


def main() -> None:
    contents = build()
    for c in yaml.safe_load(CORRECTIONS.read_bytes())["corrections"]:
        print(f"{c['item_id']}: {c['was']} -> {c['reference_answer']}  {c['gold_evidence_sets']}")
    print(f"golden_v2 sha256 {json.loads(contents[1])['sha256']}")
    if "--write" in sys.argv:
        write_outputs(DATASET, MANIFEST, contents)
        print(f"wrote {repo_relative(DATASET)} and {repo_relative(MANIFEST)}")
    else:
        print("dry run; pass --write to write the files")


if __name__ == "__main__":
    main()
