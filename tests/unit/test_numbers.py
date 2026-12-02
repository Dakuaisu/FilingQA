from decimal import Decimal

import pytest

from api.numbers import NumberFormatError, apply_scale, parse_number, to_base_units
from api.parse.ixbrl import extract


@pytest.mark.parametrize(("text", "value"), [
    ("$7,286", "7286"), ("7,286", "7286"), ("7286", "7286"), ("(7,286)", "-7286"),
    ("7,286.5", "7286.5"), ("\u22127", "-7"), ("—", "0"), ("7\u202f286", "7286"),
])  # fmt: skip
def test_number_normalization(text, value):
    assert parse_number(text) == Decimal(value)


def test_grouping_is_legacy_compatible_and_input_must_be_tokenized_first():
    # Space grouping is intentionally permissive in the frozen parser. This is
    # one number token, not a way to read multiple figures out of a table cell.
    assert parse_number("7 286") == 7286
    with pytest.raises(NumberFormatError):
        parse_number("7,286 and 9,000")


def test_scale_and_base_units():
    assert apply_scale(Decimal("7286"), 6) == 7286000000
    assert apply_scale(Decimal("12.5"), -2) == Decimal("0.125")
    for scale, expected in ((None, 2), ("thousands", 2000), ("millions", 2000000),
                            ("billions", 2000000000)):  # fmt: skip
        assert to_base_units(Decimal("2"), scale) == expected
    with pytest.raises(NumberFormatError, match="unknown unit scale"):
        to_base_units(Decimal("2"), "hundreds")


def test_ixbrl_span_retains_printed_text_and_applies_scale_and_sign():
    raw = b"""<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">
      <body><div>Inventories <ix:nonFraction name="us-gaap:InventoryNet" contextRef="example"
         scale="6" sign="-">7,286</ix:nonFraction></div></body></html>"""
    doc = extract(raw)
    (span,) = doc.spans
    assert span.value == -7286000000
    assert doc.text[span.char_start : span.char_end] == span.raw_text == "7,286"
