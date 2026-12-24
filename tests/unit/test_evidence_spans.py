"""Quoted evidence mapped to chunk ids."""

from __future__ import annotations

import pytest

from eval.evidence_spans import ChunkText, chunk_groups, evidence_sets

QUOTE = "Sales rose. Costs fell."


def prose(chunk_id: str, start: int, end: int, text: str) -> ChunkText:
    return ChunkText(chunk_id, "prose", start, end, text)


def table(chunk_id: str, start: int, end: int) -> ChunkText:
    return ChunkText(chunk_id, "table", start, end, "| Revenue | 5 |")


def span(start: int, end: int, text: str = QUOTE, accession: str = "a") -> dict:
    return {"accession": accession, "start": start, "end": end, "text": text}


def test_every_overlapping_chunk_that_holds_the_quote_is_an_option():
    chunks = [
        prose("p1", 0, 50, "Intro. Sales  rose.\nCosts fell."),
        prose("p2", 20, 90, "Sales rose. Costs fell. More."),
        prose("p3", 60, 120, "Sales rose. Costs fell. A later repeat."),
    ]
    assert chunk_groups(span(20, 45), chunks) == [["p1"], ["p2"]]


def test_pieces_of_a_split_paragraph_are_told_apart_by_text():
    chunks = [prose("p.0", 0, 100, "First piece."), prose("p.1", 0, 100, QUOTE)]
    assert chunk_groups(span(40, 63), chunks) == [["p.1"]]


def test_a_quote_cut_in_two_needs_both_chunks():
    chunks = [prose("p.0", 0, 100, "Intro. Sales rose."), prose("p.1", 0, 100, "Costs fell. End.")]
    assert chunk_groups(span(40, 63), chunks) == [["p.0", "p.1"]]


def test_a_quote_no_two_chunks_hold_has_no_group():
    assert chunk_groups(span(40, 63), [prose("p", 0, 100, "Something else.")]) == []


def test_a_table_row_belongs_to_the_part_that_covers_it():
    chunks = [table("t.0", 0, 50), table("t.1", 50, 100)]
    assert chunk_groups(span(60, 70, "| Revenue | 5 |"), chunks) == [["t.1"]]


def test_sets_combine_one_place_per_fact_and_drop_supersets():
    chunks = {"a": [table("a1", 0, 50), table("a2", 50, 100)], "b": [table("b1", 0, 50)]}
    first = [span(10, 20), span(10, 20, accession="b")]
    second = [span(60, 70), span(30, 40)]
    assert evidence_sets([first, second], chunks.__getitem__) == [["a1"], ["a2", "b1"]]


def test_a_cited_place_without_a_chunk_is_an_error():
    with pytest.raises(ValueError, match="no chunk holds a:5"):
        evidence_sets([[span(5, 9)]], lambda _: [])
