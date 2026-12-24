"""Whether table text names the period a figure is for."""

from __future__ import annotations

from datetime import date

import pytest

from scripts.check_table_periods import prints_period


@pytest.mark.parametrize(
    ("text", "end", "expected"),
    [
        ("| | Three Months Ended March 31, 2025 |", date(2025, 3, 31), True),
        ("| | Three Months Ended March 31, 2025 |", date(2024, 3, 31), False),
        ("| | March 31, 2025 |\n| | December 31, 2024 |", date(2024, 12, 31), True),
        ("| | Sept. 29, 2024 | Oct. 1, 2023 |", date(2024, 9, 29), True),
        ("| | 2025 | 2024 |", date(2024, 12, 31), True),  # years alone
        ("| | 2023 | 2022 |", date(2024, 2, 3), True),  # Target's fiscal 2023
        ("| Market 12 | 2024 |", date(2024, 12, 31), True),  # "Market 12" is not a date
        ("| Loans | 5 |", date(2024, 12, 31), False),
    ],
)
def test_prints_period(text, end, expected):
    assert prints_period(text, end) is expected
