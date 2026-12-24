"""golden_v2: golden_v1 with two answers corrected (F-155)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from eval.golden_policy import GOLDEN_V2_SHA256, is_golden
from scripts import golden_v2

CORRECTED = {"seed_0008", "seed_0041"}


def rows(path: Path) -> dict[str, dict]:
    lines = path.read_text(encoding="utf-8").split("\n")
    return {r["item_id"]: r for r in (json.loads(x) for x in lines if x)}


def test_the_committed_files_are_what_the_script_builds():
    dataset, manifest = golden_v2.build()
    assert golden_v2.DATASET.read_bytes() == dataset
    assert golden_v2.MANIFEST.read_bytes() == manifest
    assert hashlib.sha256(dataset).hexdigest() == GOLDEN_V2_SHA256
    assert is_golden({"eval/datasets/golden_v2.jsonl": GOLDEN_V2_SHA256})


def test_a_version_is_only_golden_under_its_own_name():
    assert not is_golden({"eval/datasets/golden_v1.jsonl": GOLDEN_V2_SHA256})


def test_only_the_corrected_items_differ_from_v1():
    old, new = rows(golden_v2.V1), rows(golden_v2.DATASET)
    assert list(old) == list(new)
    same = {i for i in old if {**old[i], "dataset_version": "golden_v2"} == new[i]}
    assert old.keys() - same == CORRECTED
    assert not any(new[i]["reviewed_by_human"] for i in CORRECTED)


def test_the_fast_subset_has_no_corrected_item():
    # So a gate run on golden_v2 can still be compared with a baseline from golden_v1.
    subset = yaml.safe_load(Path("eval/fast_subset_v2.yaml").read_text(encoding="utf-8"))
    assert not CORRECTED & {i for ids in subset["items"].values() for i in ids}


def test_a_correction_must_match_the_answer_it_replaces():
    item = rows(golden_v2.V1)["seed_0008"]
    fix = {
        "item_id": "seed_0008",
        "was": "something else",
        "reference_answer": "$(3,424)",
        "gold_evidence_sets": [["a:1.0:1.0"]],
    }
    with pytest.raises(ValueError, match="answer is not"):
        golden_v2.correct([item], [fix])
    with pytest.raises(ValueError, match="unknown items"):
        golden_v2.correct([item], [{**fix, "item_id": "seed_9999"}])
