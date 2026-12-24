"""Headings a table restates part-way down (F-154). Row shapes copied from real filings."""

from __future__ import annotations

from api.chunk.headings import carried_rows, heading_blocks

ASSET = ["Loans", "5", "6"]


def test_a_date_row_is_carried_to_a_part_that_starts_below_it():
    body = [ASSET, ["", "December 31, 2024", ""], ["Commercial:", "", ""], ASSET, ASSET]
    blocks = heading_blocks(body, 2026)
    assert blocks == [range(1, 2)]  # the section label below the date is not a heading
    assert carried_rows(body, blocks, 4) == [1]
    assert carried_rows(body, blocks, 1) == []  # the part prints the row itself


def test_restated_columns_are_carried_with_the_labels_around_them():
    body = [
        ASSET,
        ["Balance Sheet", "", ""],
        ["", "Three Months Ended September 30", ""],
        ["Average", "2023", "2022"],
        ASSET,
        ASSET,
    ]
    assert carried_rows(body, heading_blocks(body, 2024), 5) == [1, 2, 3]


def test_a_bare_date_keeps_the_columns_restated_above_it():
    # XOM's segment table: new column names and a period, figures, then only a date.
    body = [
        ["(millions of dollars)", "Upstream", "Energy Products"],
        ["Three Months Ended March 31, 2025", "", ""],
        ASSET,
        ["As of March 31, 2025", "", ""],
        ASSET,
        ASSET,
    ]
    assert carried_rows(body, heading_blocks(body, 2026), 5) == [0, 3]


def test_a_part_starting_inside_a_heading_carries_only_the_rows_above_it():
    body = [ASSET, ["", "Nine Months Ended", ""], ["(MILLIONS)", "Oct. 1, 2023", ""], ASSET]
    assert carried_rows(body, heading_blocks(body, 2024), 2) == [1]


def test_a_heading_may_hold_a_long_column_label():
    # JPM's Level 3 tables: the period is the row label beside long column names.
    body = [
        ASSET,
        ["Three months ended June 30, 2024 (in millions)", "Fair value at April 1, 2024",
         "Change in unrealized (gains)/losses related to financial instruments held at "
         "June 30, 2024"],
        ["", "Purchases", "Sales"],
        ASSET,
        ASSET,
    ]  # fmt: skip
    assert carried_rows(body, heading_blocks(body, 2025), 4) == [1, 2]


def test_rows_that_only_mention_a_date_or_a_future_year_are_not_headings():
    body = [
        ASSET,
        ["Balance at March 31, 2025", "", ""],
        ASSET,
        ["Ibrance", "2027", "2028"],  # PFE patent expiry years
        ASSET,
        ["(1) Includes a 2022 charge", "", ""],
        ASSET,
    ]
    assert heading_blocks(body, 2025) == []


def test_merged_figures_are_figures():
    body = [["Net change", "3,030 (733) 2,297", "(2,565) 615 NM"], ["2024", "", ""], ASSET, ASSET]
    assert carried_rows(body, heading_blocks(body, 2025), 3) == [1]
