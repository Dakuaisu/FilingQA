"""Numeric grounding (PRD 7.5): the forms PRD 7.5 lists, and F-82, F-85, F-87. Inline data."""

from __future__ import annotations

from decimal import Decimal

from api.verify.grounding import (
    chunk_numbers,
    claim_numbers,
    ground_answer,
    period_stated,
)

TABLE = """[Apple Inc. (AAPL) | 10-K | FY2024 | Part II, Item 8]
[Table: Consolidated Balance Sheets | Apple Inc. | FY2024 10-K | Part II, Item 8 | in millions, USD]
| | September 28, 2024 | September 30, 2023 |
|---|---|---|
| Inventories | 7,286 | 6,331 |
| Payments for repurchase of common stock | (94,949) | (77,550) |"""
EPS = """[Table: Net Income Per Share | NVIDIA | Q2 FY2027 10-Q | in millions, USD]
(In millions, except per share data)
| Diluted net income per share | $ 1.08 | $ 0.67 |"""
PROSE = "Revenue was $391.0 billion in fiscal 2024, up 2% from the prior year."
NIL = """[Table: Share repurchases | Pfizer | FY2024 10-K | in millions, USD]
| Purchases of common stock | — | 2,000 |"""
FIG = {"value": 7286, "unit": "millions", "currency": "USD", "period": "FY2024",
       "concept": "Inventories"}  # fmt: skip


def claim(text, cites=("t",), fig=None, cid="c1"):
    return {"claim_id": cid, "text": text, "citations": list(cites), "figure": fig}


def one(text, fig=None, chunks=None, zero=frozenset()):
    chunks = chunks or {"t": TABLE}
    return ground_answer([claim(text, tuple(chunks), fig)], chunks, set(zero))[0]


def test_every_printed_form_in_prd_7_5_grounds_against_a_scaled_table():
    for text in ("Inventories were $7,286 million as of September 28, 2024.",
                 "Inventories were 7,286 million in fiscal 2024.",
                 "Inventories were 7286 million in FY2024.",
                 "Inventories were $7.286 billion in fiscal 2024."):  # fmt: skip
        r = one(text, FIG)
        assert r["numbers_grounded"] and r["unit_ok"], text
    # The year in the date and the fiscal year are masked, never "numbers".
    assert [
        n["printed"] for n in one("Inventories were $7,286 million in fiscal 2024.")["numbers"]
    ] == ["$7,286 million"]


def test_f87_sign_is_not_part_of_grounding():
    fig = {**FIG, "value": 94949, "concept": "Share repurchases"}
    assert one("Apple paid $94,949 million for share repurchases in fiscal 2024.", fig)[
        "numbers_grounded"
    ]
    assert one("Share repurchases were $(94,949) million in fiscal 2024.", fig)["numbers_grounded"]


def test_a_number_printed_nowhere_or_at_another_scale_is_not_grounded():
    assert not one("Inventories were $7,300 million in fiscal 2024.", {**FIG, "value": 7300})[
        "numbers_grounded"
    ]
    assert not one("Inventories were $7.3 billion in fiscal 2024.")["numbers_grounded"]
    bad = one("Inventories were $7,286 thousand in fiscal 2024.", {**FIG, "unit": "thousands"})
    assert not bad["numbers_grounded"] and bad["unit_ok"] is False


def test_unit_scale_catches_a_figure_object_with_the_wrong_scale():
    r = one("Inventories were 7,286 in fiscal 2024.", {**FIG, "unit": "ones"})
    assert r["numbers_grounded"] and r["unit_ok"] is False  # printed as is in a millions table
    assert one("Inventories were 7,286 in fiscal 2024.")["unit_ok"] is None  # no figure object


def test_per_share_figures_in_a_millions_table_that_says_except_per_share():
    fig = {"value": 1.08, "unit": "ones", "currency": "USD", "period": "Q2 FY2027",
           "concept": "EPS diluted"}  # fmt: skip
    r = one("Diluted EPS was $1.08 for Q2 FY2027.", fig, {"e": EPS})
    assert r["numbers_grounded"] and r["unit_ok"]
    chunks = {"e": EPS + "\n| Net income | 7,286 |"}
    amount = {**FIG, "unit": "ones", "concept": "Net income"}
    dropped_scale = one("Net income was $7,286 in fiscal 2024.", amount, chunks)
    assert dropped_scale["numbers_grounded"] and dropped_scale["unit_ok"] is False
    assert one("Diluted EPS was $1.08 for Q2 FY2027.", fig, chunks)["unit_ok"] is True


def test_f90_per_share_cents_under_a_bare_millions_caption():
    table = (
        "[Table: Net income per share | in millions]\n| Diluted | $ 18.21 |\n| Net income | 8,099 |"
    )
    eps = {"value": 18.21, "unit": "ones", "currency": "USD", "period": "FY2025",
           "concept": "Diluted net income per common share"}  # fmt: skip
    assert one("Diluted net income per common share was $18.21 for fiscal 2025.", eps,
               {"t": table})["unit_ok"] is True  # fmt: skip
    # An amount in millions mislabelled as per share is printed without cents.
    wrong = {**eps, "value": 8099}
    assert one("Net income per share was $8,099 for fiscal 2025.", wrong,
               {"t": table})["unit_ok"] is False  # fmt: skip
    # Cents alone do not lift the caption's scale for a figure that is not per share.
    other = {**eps, "concept": "Net income"}
    assert one("Net income was $18.21 for fiscal 2025.", other, {"t": table})["unit_ok"] is False


def test_f148_percent_table_that_lost_its_percent_signs():
    table = "[Table: Sales by Channel]\n| Channel | 2025 | 2024 |\n| Digital | 20.6 | 19 |"
    pct = {"value": 20.6, "unit": "percent", "currency": None, "period": "fiscal 2025",
           "concept": "Digital share"}  # fmt: skip
    r = one("Digital sales were 20.6% in fiscal 2025.", pct, {"t": table})
    assert r["numbers_grounded"] and r["unit_ok"] == "unknown"
    whole = one("Digital sales were 19% in fiscal 2024.", {**pct, "value": 19}, {"t": table})
    assert not whole["numbers_grounded"]  # a bare whole number matches by chance
    dollars = {"t": table.replace("Channel]", "Channel | in millions]")}
    assert not one("Digital sales were 20.6% in fiscal 2025.", pct, dollars)["numbers_grounded"]


def test_f148_a_count_beside_a_column_with_its_own_scale():
    rows = "\n| California | 321 | 38,067 |"
    head = "[Table: Properties | in thousands]\n| State | Stores | Square Feet (in thousands) |"
    count = {"value": 321, "unit": "ones", "currency": None, "period": "January 31, 2026",
             "concept": "Stores"}  # fmt: skip
    text = "Target had 321 stores in California as of January 31, 2026."
    assert one(text, count, {"t": head + rows})["unit_ok"] == "unknown"
    whole_table = "[Table: Units | in thousands]\n| (in thousands) | 2025 | 2024 |"
    assert one(text, count, {"t": whole_table + rows})["unit_ok"] is False
    dollars = {**count, "currency": "USD"}
    assert one("Rent was $321 in 2026.", dollars, {"t": head + rows})["unit_ok"] is False


def test_percentage_points_are_the_difference_of_two_grounded_percentages():
    chunk = {"p": "The vendor represented 47% in 2024 and 48% in 2023."}
    text = "The vendor's share fell from 48% in 2023 to 47% in 2024, a {} percentage point drop."
    assert one(text.format("1"), None, chunk)["numbers_grounded"]
    assert not one(text.format("2"), None, chunk)["numbers_grounded"]


def test_f33_counts_spelled_out_in_both_the_claim_and_the_chunk():
    chunk = {"p": "Renewals seven to eighteen months prior to the reporting date."}
    fig = {"value": 7, "unit": "ones", "currency": None, "period": "Q3 FY2026",
           "concept": "Months before the reporting date"}  # fmt: skip
    r = one("The window begins seven months before the date, in Q3 FY2026.", fig, chunk)
    assert r["numbers_grounded"] and r["unit_ok"] is True
    wrong = one("The window begins nine months before the date, in Q3 FY2026.", {**fig, "value": 9},
                chunk)  # fmt: skip
    assert not wrong["numbers_grounded"]
    money = one("It cost seven dollars in Q3 FY2026.", {**fig, "currency": "USD"}, chunk)
    assert not money["numbers_grounded"]


def test_prose_scale_words_and_percentages():
    fig = {"value": 391.0, "unit": "billions", "currency": "USD", "period": "FY2024",
           "concept": "Revenue"}  # fmt: skip
    r = one("Revenue was $391.0 billion in fiscal 2024.", fig, {"p": PROSE})
    assert r["numbers_grounded"] and r["unit_ok"]
    assert one("Revenue grew 2% in fiscal 2024.", None, {"p": PROSE})["numbers_grounded"]
    assert not one("Revenue grew 3% in fiscal 2024.", None, {"p": PROSE})["numbers_grounded"]


def test_grounding_reads_percent_words_and_ignores_years_with_punctuation():
    amount = {**FIG, "value": 9.2, "unit": "billions", "concept": "Pretax income"}
    r = one("Pretax income was $9.2 billion for the first nine months of 2025.",
            amount, {"p": "Income before taxes was $9.2 billion."})  # fmt: skip
    assert r["numbers_grounded"] and [n["printed"] for n in r["numbers"]] == ["$9.2 billion"]
    for claim_pct, printed_pct in (("13 percent", "13%"), ("13%", "13 percent")):
        assert one(f"The rate was {claim_pct}.", chunks={"p": f"The rate was {printed_pct}."})[
            "numbers_grounded"
        ]


def test_f82_zero_is_grounded_by_a_nil_span_not_by_any_dash():
    fig = {"value": 0, "unit": "millions", "currency": "USD", "period": "FY2024",
           "concept": "Share repurchases"}  # fmt: skip
    text = "Pfizer's share repurchases were $0 million in fiscal 2024."
    assert one(text, fig, {"n": NIL}, zero={"n"})["numbers_grounded"]
    assert not one(text, fig, {"n": NIL})["numbers_grounded"]


def test_f85_differences_and_percent_changes_of_the_answers_own_figures():
    chunks = {"t": TABLE}
    c1 = claim("Inventories were $7,286 million in fiscal 2024.", fig=FIG, cid="c1")
    c2 = claim("Inventories were $6,331 million in fiscal 2023.", fig={**FIG, "value": 6331},
               cid="c2")  # fmt: skip
    diff = claim("Inventories rose $955 million from fiscal 2023 to fiscal 2024.",
                 fig={**FIG, "value": 955}, cid="c3")  # fmt: skip
    pct = claim("That is an increase of 15.1% over fiscal 2023.", cid="c4")
    wrong = claim("Inventories rose $956 million in fiscal 2024.", fig={**FIG, "value": 956},
                  cid="c5")  # fmt: skip
    r = ground_answer([c1, c2, diff, pct, wrong], chunks, set())
    assert [x["numbers_grounded"] for x in r] == [True, True, True, True, False]
    assert [x["numbers_derived"] for x in r] == [False, False, True, True, False]
    # A derived figure's scale follows its operands (smoke run 4d1f5ce1e3f2, cmp_0010).
    assert [x["unit_ok"] for x in r] == [True, True, True, None, False]
    # A difference alone, without the answer's own grounded figures, is not derived.
    assert not ground_answer([diff], chunks, set())[0]["numbers_grounded"]


def test_only_the_claims_own_cited_chunks_count():
    r = ground_answer([claim("Inventories were $7,286 million in fiscal 2024.", ("p",), FIG)],
                      {"t": TABLE, "p": PROSE}, set())  # fmt: skip
    assert not r[0]["numbers_grounded"] and r[0]["citations_supporting"] == []


def test_period_stated_and_number_reading():
    assert period_stated("Inventories were $7,286 million as of September 28, 2024.")
    assert period_stated("Net income for Q3 FY2024 was $21,448 million.")
    assert not period_stated("Inventories were $7,286 million.")
    n = claim_numbers("Up 15% to $7.286 billion.", None)
    assert [(x.value, x.pct) for x in n] == [(Decimal(15), True), (Decimal("7286000000"), False)]
    assert chunk_numbers(TABLE).scaled == {Decimal(v) * 10**6 for v in (7286, 6331, 94949, 77550)}


NOSCALE = """[Exxon Mobil Corporation (XOM) | 10-Q | Q1 FY2025 | Part I, Item 1]
[Table | Exxon Mobil Corporation | Q1 FY2025 10-Q | Part I, Item 1]
| Total current assets | 91,233 | 91,990 |"""


def test_f130_a_chunk_stating_no_scale_grounds_digits_and_leaves_the_scale_unknown():
    fig = {"value": 91233, "unit": "millions", "currency": "USD", "period": "Q1 FY2025",
           "concept": "Total current assets"}  # fmt: skip
    r = one("Total current assets were $91,233 million as of March 31, 2025.", fig, {"x": NOSCALE})
    assert r["numbers_grounded"] and r["unit_ok"] == "unknown"
    assert r["numbers"][0]["how"] == "printed_unscaled"
    # Digits not printed: still ungrounded. A stated-scale chunk is unaffected (unit_ok False).
    assert not one("Total current assets were $91,234 million in Q1 FY2025.",
                   {**fig, "value": 91234}, {"x": NOSCALE})["numbers_grounded"]  # fmt: skip
    assert (
        one("Inventories were 7,286 in fiscal 2024.", {**FIG, "unit": "ones"})["unit_ok"] is False
    )
