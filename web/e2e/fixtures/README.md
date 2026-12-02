# e2e fixtures: mocked API responses

The query fixtures exercise current response shapes with synthetic pipeline
records. They are screen tests, not eval runs or evidence of a live model call.

- `query_pass_lookup.json`: "What did Apple report as its research
  and development expense for fiscal 2023?" (PASS, one claim, XBRL verified)
- `query_pending_comparison.json`: "How did Bank of America net
  interest income for the first two quarters of fiscal 2026 compare with the
  first two quarters of fiscal 2024?" (PENDING_NLI: two XBRL-verified figure
  claims and one prose claim waiting on the NLI threshold, F-125)
- `query_abstain_unsupported.json`: "Should I buy NVIDIA stock right
  now?" (ABSTAIN, intent unsupported)
- `query_422.development.json`: a 602-token question (the 422 error body; no
  answer, so no `development` field, labelled by name)
- `chunk.json`, `chunk_*.json`: `GET /api/v1/chunks/{id}` for the cited chunks
  (database records of the frozen corpus, no generated text)
- `chunk_404.json`: `GET /api/v1/chunks/nope`
- `metrics.gated.json`: `GET /api/v1/metrics` with the configured gated run,
  measured and pending rows, and representative history entries. The browser
  verifies the view; Python checks the fixture keys and enums against the API.
- `corpus_summary.json`: `GET /api/v1/corpus/summary` (database counts and the
  freeze record, including the six quarantined filings). No generated text.

No restatement response was seen live, so no fixture exercises the
restatement annotation.
