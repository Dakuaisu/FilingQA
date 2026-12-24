"""Runtime XBRL validation (PRD 6.5.4): cited filing, period end, restatement. Inline data."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from api.config import REPO_ROOT, verification
from api.verify.xbrl_check import (
    claim_kind,
    classify,
    concept_tags,
    is_change,
    load_concepts,
    of_kind,
    period_ends_for,
    printed_interval,
)

FILINGS = [("AAPL", date(2023, 9, 30), 2023, None), ("AAPL", date(2024, 9, 28), 2024, None),
           ("AAPL", date(2024, 6, 29), 2024, 3),
           ("NVDA", date(2026, 1, 25), 2026, None)]  # fmt: skip
K23, K24 = "0000320193-23-000106", "0000320193-24-000123"
FACTS = [(K23, date(2023, 9, 30), Decimal("6331000000")),
         (K24, date(2023, 9, 30), Decimal("6400000000")),  # restated in the FY2024 10-K
         (K24, date(2024, 9, 28), Decimal("7286000000"))]  # fmt: skip
M = Decimal(10) ** 6


def test_concepts_resolve_through_the_hand_written_map_only():
    cfg = verification()
    phrases = load_concepts(
        REPO_ROOT / "eval" / "concepts.yaml", REPO_ROOT / cfg["concept_synonyms"]
    )
    assert concept_tags("Inventories", phrases) == ["us-gaap:InventoryNet"]
    assert concept_tags("Total net sales", phrases)[0] == "us-gaap:Revenues"
    assert concept_tags("Net income", phrases) == ["us-gaap:NetIncomeLoss"]
    assert concept_tags("Difference in net income", phrases) == []


def test_period_text_to_period_end():
    assert period_ends_for("September 28, 2024", "AAPL", FILINGS) == [date(2024, 9, 28)]
    assert period_ends_for("FY2024", "AAPL", FILINGS) == [date(2024, 9, 28)]
    assert period_ends_for("Q3 FY2024", "AAPL", FILINGS) == [date(2024, 6, 29)]
    assert period_ends_for("Q4 FY2024", "AAPL", FILINGS) == [date(2024, 9, 28)]
    assert period_ends_for("FY2026", "NVDA", FILINGS) == [date(2026, 1, 25)]
    assert period_ends_for("last year", "AAPL", FILINGS) == []


def test_verified_restatement_contradiction_and_no_fact():
    fy24 = [date(2024, 9, 28)]
    assert classify(7286 * M, {K24}, fy24, FACTS, 0.5)["status"] == "verified"
    assert classify(7300 * M, {K24}, fy24, FACTS, 0.5)["status"] == "verified"  # within 0.5%
    # The FY2023 10-K's original figure, cited from that filing: verified, not a contradiction.
    assert classify(6331 * M, {K23}, [date(2023, 9, 30)], FACTS, 0.5)["status"] == "verified"
    # Cited from the FY2024 10-K, which restated it: the original matches another filing.
    r = classify(6331 * M, {K24}, [date(2023, 9, 30)], FACTS, 0.5)
    assert r["status"] == "restatement" and r["accession"] == K23 and r["period_ok"]
    r = classify(7500 * M, {K24}, fy24, FACTS, 0.5)
    assert r["status"] == "contradiction" and r["period_ok"] is None
    # The right number for the wrong period.
    r = classify(7286 * M, {K24}, [date(2023, 9, 30)], FACTS, 0.5)
    assert r["status"] == "contradiction" and r["period_ok"] is False
    assert classify(7286 * M, {"other"}, fy24, FACTS, 0.5)["status"] == "no_fact"
    # Sign is not compared (F-87).
    assert classify(-7286 * M, {K24}, fy24, FACTS, 0.5)["status"] == "verified"


def test_unit_kind_must_match_before_a_contradiction_is_possible():
    usd = {"value": 46.2, "unit": "percent", "currency": None, "concept": "Gross margin"}
    assert claim_kind(usd, "Gross margin was 46.2% in fiscal 2024.") is None
    eps = {"value": 6.11, "unit": "ones", "currency": "USD", "concept": "Diluted EPS"}
    assert claim_kind(eps, "Diluted EPS was $6.11.") == "per_share"
    rev = {"value": 391035, "unit": "millions", "currency": "USD", "concept": "Revenue"}
    assert claim_kind(rev, "Revenue was $391,035 million.") == "monetary"
    shares = {"value": 15, "unit": "billions", "currency": None, "concept": "Shares outstanding"}
    assert claim_kind(shares, "15 billion shares.") == "shares"
    facts = [
        (K24, date(2024, 9, 28), Decimal("7286000000"), "USD", None),
        (K24, date(2024, 9, 28), Decimal("6.11"), "USD/shares", date(2023, 10, 1)),
    ]
    assert of_kind(facts, "per_share") == [(K24, date(2024, 9, 28), Decimal("6.11"))]
    # A per-share claim never meets the dollar fact: no fact, not a contradiction.
    assert classify(Decimal("7.0"), {K24}, [date(2024, 9, 28)], of_kind(facts[:1], "per_share"),
                    0.5)["status"] == "no_fact"  # fmt: skip


def test_q4_ignores_annual_facts_even_if_they_share_the_same_period_end():
    end = date(2025, 1, 26)
    q4_value = Decimal("39331000000")
    annual = ("k", end, Decimal("130497000000"), "USD", date(2024, 1, 29))
    quarterly = ("k", end, q4_value, "USD", date(2024, 10, 28))
    no_q4 = of_kind([annual], "monetary", "Q4 FY2025")
    assert classify(q4_value, {"k"}, [end], no_q4, 0.5)["status"] == "no_fact"
    q4 = of_kind([annual, quarterly], "monetary", "fourth quarter of fiscal 2025")
    assert classify(q4_value, {"k"}, [end], q4, 0.5)["status"] == "verified"


def test_f129_a_claim_is_read_at_its_printed_precision():
    pfe = "0000078003-25-000114"
    facts = [(pfe, date(2025, 3, 30), Decimal("57639000000"))]
    end = [date(2025, 3, 30)]

    def run(value, unit="billions"):
        fig = {"value": value, "unit": unit}
        mag = Decimal(str(value)) * Decimal(10) ** {"billions": 9, "millions": 6}[unit]
        return classify(mag, {pfe}, end, facts, 0.5, printed_interval(fig))

    lo, hi = printed_interval({"value": 58, "unit": "billions"})
    assert (lo, hi) == (Decimal("57.5") * 10**9, Decimal("58.5") * 10**9)
    assert printed_interval({"value": 60, "unit": "billions"}) is None
    r = run(58)  # xbrl_0104
    assert r["status"] == "rounded" and r["period_ok"] is True
    assert run(57.6)["status"] == "verified"  # within 0.5%
    assert run(60)["status"] == "contradiction"  # one significant digit: strict rule
    assert run(57.0)["status"] == "contradiction"  # outside both the band and [56.95, 57.05)
    # xbrl_0125: Target's "$4.8 billion" vs 4,767 million; xbrl_0143: Exxon's "$4.9 billion"
    # vs 4,868 million.
    for v, fact in ((4.8, "4767000000"), (4.9, "4868000000")):
        f = [(pfe, date(2025, 3, 30), Decimal(fact))]
        mag = Decimal(str(v)) * 10**9
        out = classify(mag, {pfe}, end, f, 0.5, printed_interval({"value": v, "unit": "billions"}))
        assert out["status"] == "rounded"


def test_f128_the_three_synonyms_the_run_proved_wrong_are_gone():
    cfg = verification()
    phrases = load_concepts(
        REPO_ROOT / "eval" / "concepts.yaml", REPO_ROOT / cfg["concept_synonyms"]
    )
    for phrase in ("Allowance for credit losses", "Net sales", "Share repurchases"):
        assert concept_tags(phrase, phrases) == [], phrase
    assert concept_tags("Allowance for credit losses on loans", phrases)
    assert concept_tags("Total net sales", phrases) and concept_tags("Repurchases of common stock",
                                                                     phrases)  # fmt: skip


def test_loader_phrases_are_exactly_labels_and_written_synonyms():
    """No phrase is derived from a line-item id (the id `share_repurchases` once
    restored a removed synonym)."""
    import yaml

    from api.verify.xbrl_check import norm

    cfg = verification()
    concepts, syn = REPO_ROOT / "eval" / "concepts.yaml", REPO_ROOT / cfg["concept_synonyms"]
    phrases = load_concepts(concepts, syn)
    items = yaml.safe_load(concepts.read_text(encoding="utf-8"))["line_items"]
    written = yaml.safe_load(syn.read_text(encoding="utf-8"))
    expected = {norm(it["label"]) for it in items} | {
        norm(p) for ps in written.values() for p in ps
    }
    assert set(phrases) == expected
    derived_only = {norm(it["id"].replace("_", " ")) for it in items} - expected
    assert derived_only and not derived_only & set(phrases)


def test_f152_line_items_with_neutral_notes_are_checked_and_others_are_not():
    phrases = {
        "total assets": ["A"],
        "net interest income": ["N"],
        "total stockholders equity": ["E"],
        "cash and cash equivalents": ["C"],
    }
    for concept, tag in {
        "Total assets (period-end)": ["A"],
        "Total Assets": ["A"],
        "Total assets (period-end), selected balance sheet data": ["A"],
        "Net interest income (reported)": ["N"],
        "Net interest income (Total Corporation)": ["N"],
        "Total shareholders' investment (total stockholders' equity)": ["E"],
        "Cash and cash equivalents at end of period": ["C"],
    }.items():
        assert concept_tags(concept, phrases) == tag, concept
    for concept in (
        "Net interest income (managed basis)",
        "Total assets - Canada",
        "Total equity",
        "Total assets (CIB segment)",
        "Average total assets",
        "Change in total assets",
        "Net interest income (FTE)",
        "Net derivative assets (liabilities)",
        None,
    ):
        assert concept_tags(concept, phrases) == [], concept


def test_a_change_between_periods_is_not_compared_with_the_level():
    old, new = date(2024, 2, 3), date(2025, 2, 1)
    facts = [("A", old, Decimal(11886)), ("A", new, Decimal(12740)), ("B", old, Decimal(500))]
    assert is_change(Decimal(854), {"A"}, [new], facts, 0.5)  # the difference of two facts
    assert is_change(Decimal(999), {"A"}, [old, new], facts, 0.5)  # its period names both dates
    assert not is_change(Decimal(13500), {"A"}, [new], facts, 0.5)  # a wrong level
    assert not is_change(Decimal(12240), {"A"}, [new], facts, 0.5)  # B is not cited
