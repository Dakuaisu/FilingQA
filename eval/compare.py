"""The CI gate (PRD 11.5): a report against eval/thresholds.yaml and a baseline.

python -m eval.compare --report build/eval_fast.json \
    --baseline eval/baselines/main_fast_haiku55.json \
    [--thresholds eval/thresholds.yaml] [--md out.md]

`eval/thresholds.yaml` is the only source of threshold numbers (F-07); this file
reads it as it is. Rows (TRADEOFFS, CI gate): `absolute_minimums` and `maximums`
on the aggregate and on the handwritten slice (`by_source.handwritten` overrides
for that slice), the other `by_source` slices on their own keys, and
`regression_tolerance` on the aggregate against a baseline drawn from the same
subset (F-12). A metric that is pending, not measured or missing fails: a gate
that cannot evaluate a gated metric does not pass. Development reports cannot
pass. Exit status 1 on any failure.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

from api.config import REPO_ROOT
from eval.golden_policy import complete_golden_report, eligible_report


def _gen(key):
    return lambda c: (c.get("generation") or {}).get(key, (c.get("generation") or {}).get("status"))


def _abst(key):
    return lambda c: (c.get("abstention") or {}).get(key)


METRICS = {
    "answer_correctness": lambda c: (
        (c.get("answer_correctness") or {}).get("normalized_mean")
        if (c.get("answer_correctness") or {}).get("complete") is True
        else None
    ),
    "sufficiency_at_10": lambda c: c.get("sufficiency@10"),
    "faithfulness_pre": _gen("faithfulness_pre"),
    "claim_retention": _gen("claim_retention"),
    "citation_coverage": _gen("citation_coverage"),
    "xbrl_contradiction": _gen("xbrl_contradiction_rate"),
    "false_answer_rate": _abst("false_answer_rate"),
    "over_abstention_rate": _abst("over_abstention_rate"),
    "cost_per_query": lambda c: c.get("cost_per_query", "pending: cost not in this report (F-134)"),
}


NO_RUN = "pending: no eligible evaluation run"
NO_BASELINE = "pending: no baseline report"
# Tolerances read as a fraction of the baseline. In dollars, +0.20 would allow a query
# costing under $0.01 to become twenty times dearer (H-27, F-134).
RELATIVE_TOLERANCE = {"cost_per_query"}
CORPUS_IDENTITY = ("bm25_index_key", "parser_version", "chunker_version", "k")
COMPARISON_NOTES = ("backend", "model_requested", "hardware_dependent")


def value(report: dict | None, scope: str, metric: str, missing: str = NO_BASELINE):
    """(number, None) or (None, why it cannot be evaluated)."""
    if report is None:
        return None, missing
    if metric == "natural_phrasing_gap":
        gap = report.get("natural_phrasing_gap")
        if scope == "aggregate" and isinstance(gap, dict):
            v = gap.get("gap")
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v), None
        return None, "pending: natural-phrasing gap unavailable; rebuild report"
    col = report["columns"].get(scope)
    if col is None:
        why = (
            "hand-written items not yet authored (F-103)" if scope == "handwritten" else "no items"
        )
        return None, f"pending: {scope} slice empty, {why}"
    if metric not in METRICS:
        return None, f"unknown metric {metric!r}"
    v = METRICS[metric](col)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        if isinstance(v, str) and v.startswith("pending"):
            return None, v
        return None, f"pending: {v if isinstance(v, str) else 'not measurable on this report'}"
    return float(v), None


def _row(metric, scope, rule, threshold, v, why, ok, base=None) -> dict:
    status = "pending" if why and why.startswith("pending") else ("pass" if ok else "fail")
    return {"metric": metric, "scope": scope, "rule": rule, "threshold": threshold, "value": v,
            "baseline": base, "status": status, "why": why}  # fmt: skip


def _check(report, metric, scope, rule, t) -> dict:
    v, why = value(report, scope, metric, NO_RUN)
    ok = why is None and (v >= t if rule == "min" else v <= t)
    return _row(metric, scope, rule, t, v, why, ok)


def _cohort_sizes(report: dict | None) -> str:
    gap = (report or {}).get("natural_phrasing_gap")
    if not isinstance(gap, dict):
        return "cohort sizes unavailable"
    return ", ".join(f"{group} n={(gap.get(group) or {}).get('eligible', '?')}"
                     for group in ("natural", "generated"))  # fmt: skip


def rows(report: dict | None, thresholds: dict, baseline: dict | None) -> list[dict]:
    """One row per gated (metric, scope); see the module docstring. `report` None:
    no gated run exists, and every row is pending for that reason."""
    minimums = thresholds.get("absolute_minimums") or {}
    maximums = thresholds.get("maximums") or {}
    by_source = thresholds.get("by_source") or {}
    hand = by_source.get("handwritten") or {}
    out = []
    for rule, table in (("min", minimums), ("max", maximums)):
        for metric, t in table.items():
            out.append(_check(report, metric, "aggregate", rule, t))
            out.append(_check(report, metric, "handwritten", rule, hand.get(metric, t)))
    out += [
        _check(report, m, "handwritten", "min", t) for m, t in hand.items() if m not in minimums
    ]
    for scope, table in by_source.items():
        if scope != "handwritten":
            out += [_check(report, m, scope, "min", t) for m, t in (table or {}).items()]
    incompatible, notes = None, []
    if report is not None and baseline is not None:
        different = [key for key in CORPUS_IDENTITY if report.get(key) != baseline.get(key)]
        if different:
            incompatible = "report and baseline differ on " + ", ".join(different)
        elif (baseline.get("subset") or {}).get("sha256") != (report.get("subset") or {}).get(
            "sha256"
        ):
            incompatible = "baseline is not from the same subset (F-12)"
        notes = [f"{key}: report {report.get(key)!r}, baseline {baseline.get(key)!r}"
                 for key in COMPARISON_NOTES if report.get(key) != baseline.get(key)]  # fmt: skip
    for metric, tol in (thresholds.get("regression_tolerance") or {}).items():
        v, why = value(report, "aggregate", metric, NO_RUN)
        b, bwhy = value(baseline, "aggregate", metric)
        why = incompatible or why or bwhy
        relative = metric in RELATIVE_TOLERANCE
        limit = tol * b if relative and b is not None else tol
        ok = why is None and ((v - b) >= limit if tol < 0 else (v - b) <= limit)
        rule = f"delta {tol:+.0%}" if relative else f"delta {tol:+}"
        row = _row(metric, "aggregate", rule, tol, v, why, ok, b)
        details = list(notes)
        if metric == "natural_phrasing_gap" and report is not None:
            details.append(f"report: {_cohort_sizes(report)}; baseline: {_cohort_sizes(baseline)}")
        if details:
            row["why"] = "; ".join(([why] if why else []) + details)
        out.append(row)
    if report is not None and "datasets" in report and not complete_golden_report(report):
        out.append(_row("dataset", "run", "complete frozen golden", None, None,
                        "pending: not a complete frozen-golden report", False))  # fmt: skip
    if report is not None and report.get("development_run") and not eligible_report(report):
        out.append(_row("backend", "run", "eligible evaluation", None,
                        report.get("backend"), "development run is not an eligible evaluation",
                        False))  # fmt: skip
    if baseline is not None and (
        ("datasets" in baseline and not complete_golden_report(baseline))
        or (baseline.get("development_run") and not eligible_report(baseline))
    ):
        out.append(_row("baseline", "run", "complete non-development report", None, None,
                        "pending: baseline is incomplete or development-only", False))  # fmt: skip
    return out


def passed(table: list[dict]) -> bool:
    return bool(table) and all(r["status"] == "pass" for r in table)


def _f(v) -> str:
    return "-" if v is None else f"{v:.3f}" if isinstance(v, float) else str(v)


def format_table(table: list[dict], markdown: bool = False) -> str:
    head = ["metric", "scope", "rule", "threshold", "value", "baseline", "status", "why"]
    cells = [[r["metric"], r["scope"], r["rule"], _f(r["threshold"]), _f(r["value"]),
              _f(r["baseline"]), r["status"].upper(), r["why"] or ""] for r in table]  # fmt: skip
    verdict = "GATE PASSED" if passed(table) else "GATE FAILED"
    if markdown:
        lines = [f"### Eval gate: {verdict}", "", "| " + " | ".join(head) + " |",
                 "|" + "---|" * len(head)]  # fmt: skip
        lines += ["| " + " | ".join(c) + " |" for c in cells]
        return "\n".join(lines) + "\n"
    widths = [max([len(head[i]), *(len(c[i]) for c in cells)]) for i in range(len(head) - 1)]

    def fmt(row):
        return "  ".join(x.ljust(w) for x, w in zip(row, widths, strict=False)) + "  " + row[-1]

    return "\n".join([verdict, fmt(head), *(fmt(c) for c in cells)])


def arg(name: str, default: str | None = None) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> None:
    report = json.loads(Path(arg("--report")).read_text(encoding="utf-8"))
    thresholds = yaml.safe_load(
        (REPO_ROOT / arg("--thresholds", "eval/thresholds.yaml")).read_text(encoding="utf-8")
    )
    bpath = Path(arg("--baseline")) if arg("--baseline") else None
    baseline = json.loads(bpath.read_text(encoding="utf-8")) if bpath and bpath.exists() else None
    table = rows(report, thresholds, baseline)
    print(format_table(table))
    if arg("--md"):
        Path(arg("--md")).write_text(format_table(table, markdown=True), encoding="utf-8")
    sys.exit(0 if passed(table) else 1)


if __name__ == "__main__":
    main()
