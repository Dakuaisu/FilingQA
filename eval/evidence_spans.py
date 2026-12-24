"""Turn quoted evidence into chunk ids of whichever corpus is loaded.

Chunk ids change when the chunker changes; a quote's place in its filing does not.
Evidence kept as character ranges in the filing text can therefore score two corpora
with the same questions, which is what makes a chunking comparison fair.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import product


@dataclass(frozen=True)
class ChunkText:
    chunk_id: str
    chunk_type: str  # 'prose' | 'table'
    char_start: int
    char_end: int
    raw_text: str


def _squash(text: str) -> str:
    """Chunk text collapses whitespace and the filing does not, so compare without any."""
    return "".join(text.split())


def _longest(size: int, piece: Callable[[int], str], text: str) -> int:
    """The largest n for which `piece(n)` is in `text`. A longer piece contains the
    shorter ones, so the search can halve."""
    low, high = 0, size
    while low < high:
        mid = (low + high + 1) // 2
        if piece(mid) in text:
            low = mid
        else:
            high = mid - 1
    return low


def chunk_groups(span: dict, chunks: list[ChunkText]) -> list[list[str]]:
    """Every smallest group of chunks holding the whole span: single chunks, or pairs
    when the chunker cut the quote in two. Empty when neither holds it.

    `span` has `start`, `end` and `text`; `chunks` are those of its filing. Table parts
    tile their table, so a row's offsets name its chunk. Prose is matched on its text
    as well, because all pieces of a split paragraph carry the paragraph's offsets.
    """
    near = [c for c in chunks if c.char_start < span["end"] and span["start"] < c.char_end]
    rows = [
        c
        for c in near
        if c.chunk_type == "table" and c.char_start <= span["start"] and span["end"] <= c.char_end
    ]
    if rows:
        return [[c.chunk_id] for c in rows]

    quote, size = _squash(span["text"]), len(_squash(span["text"]))
    texts = {c.chunk_id: _squash(c.raw_text) for c in near if c.chunk_type == "prose"}
    whole = [[chunk_id] for chunk_id, text in texts.items() if quote in text]
    if whole:
        return whole
    heads = {i: _longest(size, lambda n: quote[:n], text) for i, text in texts.items()}
    tails = {i: _longest(size, lambda n: quote[size - n :], text) for i, text in texts.items()}
    return [[a, b] for a in texts for b in texts if a != b and heads[a] + tails[b] >= size]


def evidence_sets(
    evidence: list[list[dict]], chunks_of: Callable[[str], list[ChunkText]]
) -> list[list[str]]:
    """Gold evidence sets for one item.

    `evidence` has one list per fact the answer needs: the cited place first, then any
    other places that state the same fact. One place per fact makes a sufficient set.
    """
    options = []
    for places in evidence:
        groups = [chunk_groups(p, chunks_of(p["accession"])) for p in places]
        if not groups[0]:
            raise ValueError(f"no chunk holds {places[0]['accession']}:{places[0]['start']}")
        options.append([g for found in groups for g in found])
    sets = {frozenset(c for group in choice for c in group) for choice in product(*options)}
    return sorted(sorted(s) for s in sets if not any(other < s for other in sets))
