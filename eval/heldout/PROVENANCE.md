# Held-out v1 draft provenance

Assembled in AC, NT, BJ, PX batch order from `build/heldout-{ac,nt,bj,px}.jsonl`.
The 60 model-drafted items cover eight issuers: 25 financial numeric/comparison
items, 25 prose items, and 10 unanswerable items. Numeric items are XBRL-style
questions grounded in filing text; inline XBRL tagging is not required and
these items are not represented as reconciled XBRL facts.

The batch authors checked the answers against live rebuild chunk text.
`build/heldout-validation.md` records a central check of all 60 items, all 51
distinct cited chunk IDs in that check, and the absence of the requested issuer
fiscal years for all ten negatives. The assembled inputs cite 52 distinct
chunks; all 52 were fetched read-only from the live rebuild for the worksheet.
The offline check using the pinned BGE embedding model
found zero cosine similarities strictly above 0.92 against 392 golden items,
283 candidate rows, or within the held-out draft. The maxima were respectively
0.9138839244842529, 0.8791563510894775, and 0.8964205980300903.

AC05 retains the corrected first-quarter SG&A change: $6,607 million to
$6,786 million, up $179 million, checked in both cited chunks. Each negative
has an explicit rationale. The review worksheet groups cited excerpts by
evidence set and leaves owner decisions blank. `source` is `heldout`, each
item is tagged `model_drafted`, and `reviewed_by_human` is false throughout.
This is a draft awaiting owner review, not a freeze or an evaluation result.

# Held-out v2 provenance

49 questions written by a model on 2026-12-24, before any change to the chunker. They exist
to compare two chunkings of the same filings on questions nobody tuned against. They are
not independently human-written, so F-103 stays open, and no person has reviewed them.

**Passages.** A seeded draw (seed 20261224) took 72 passages from 68 filings: for each of
the eight companies, five stretches of text, two tables, and two pairs of the same table in
two filings. It read the filing text rather than chunks, and skipped boilerplate items and
every place an existing question already cites.

**Writing.** `gpt-6.2-astra` wrote five questions per company (three on text, one on a table,
one comparing two filings) and ten that should be declined (five asking for investment
advice, five unanswerable). It saw the passages and the writing rules only, with no tools
and no access to code, documentation or other questions. An earlier set of 50 was thrown
away without being run: its authors had seen the README's list of weak spots, and they were
the same model family as the generator.

**Checking.** `gpt-6.2-sol` answered each question from its passage without seeing the key,
then compared the key, that answer, the cited evidence and similar places elsewhere in the
company's filings. 47 of 50 passed the first time. The author corrected the other three
from the checker's reason; two then passed, and `BAC-P2` failed twice more and was dropped.
Of the ten questions to decline, four were checked against the 15 closest places in the
filings; the five advice questions and the one on a company outside the corpus need no such
check. `review_v2.jsonl` holds every verdict.

**Similarity.** With the pinned embedding model, the closest of 463 existing questions has
cosine 0.879, and the closest pair inside the set 0.814; the limit is 0.92.

**Evidence** is kept as character ranges in the filing text, with the other places that
state the same fact. `scripts/heldout_items.py` turns it into the chunk ids of whichever
corpus is loaded.

**Limits.** Author and checker are one model family, and the checker is also the judge that
scores faithfulness. Other places stating a fact were found by keyword search and accepted
on the checker's word, so some may be missing.

**Seal.** SHA-256 `ce916883e97f2a192ff7fa8ef48ee52df19aab7125a8536c389909b4ffe018d9` for
`heldout_v2_source.jsonl` and `bf4cc6bd76bea40c5fb419f082c736def15c6026ceb916ccc2c419cdae005d68`
for `review_v2.jsonl`.

**Rendered file.** `heldout_v2.jsonl` is what `scripts/heldout_items.py` writes for the
current corpus, SHA-256 `a1d4a20d42dbccf9bbd2c97e0fdf258d8b0c8a8b8d7ae6d97a3f0cca7b58a8ee`.
The rebuilt chunks (F-154) give the same bytes, because none of the cited places is in a
table part whose text they change. This set can therefore show whether the new chunks do
harm, but not whether repeating the table headings helps.
