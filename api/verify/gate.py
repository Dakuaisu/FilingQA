"""The verification gate (PRD 7.5): every check on every claim, then the verdict.

Figure claims: citation validity, numeric grounding, unit scale, period stated,
entity match, XBRL agreement. Prose claims: citation validity, entity match, NLI
against each cited chunk. `claims_pre` is the generator's list with `checks`
added; `claims_post` the supported claims (PRD 7.5, 11.2).
Decisions in TRADEOFFS (numeric grounding; runtime XBRL validation; NLI; gate).
"""

from __future__ import annotations

import copy
import re
from decimal import Decimal

from api.config import REPO_ROOT, verification
from api.query.router import PERIOD_ENDS_SQL
from api.verify.grounding import figure_value, ground_answer
from api.verify.verdict import verdict
from api.verify.xbrl_check import (
    XbrlIndex,
    claim_kind,
    classify,
    concept_tags,
    is_change,
    load_concepts,
    norm,
    of_kind,
    period_ends_for,
    printed_interval,
)


def accession_of(chunk_id: str) -> str:
    return chunk_id.split(":", 1)[0]


def targets_in(question: str, names: dict[str, list[str]]) -> set[str]:
    """Tickers whose ticker or a company name appears in the question text."""
    out = set()
    for ticker, ns in names.items():
        for n in [ticker, *ns]:
            # Ordinary financial language ("cost of sales", "price target") is
            # not a company mention. Require the ticker/proper-name casing here.
            flags = 0 if (ticker, n.casefold()) in {("COST", "cost"), ("TGT", "target")} else re.I
            if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", question, flags):
                out.add(ticker)
                break
    return out


class Gate:
    def __init__(self, conn, company_names: dict[str, str], nli=None):
        cfg = verification()
        self.prose_check = cfg["prose_check"]
        self.prose_judge_model = cfg.get("prose_judge_model")
        self.conn, self.nli, self.tol = conn, nli, cfg["xbrl_match_tolerance_pct"]
        self.phrases = load_concepts(REPO_ROOT / "eval" / "concepts.yaml",
                                     REPO_ROOT / cfg["concept_synonyms"])  # fmt: skip
        self.filings = conn.execute(PERIOD_ENDS_SQL).fetchall()
        self.ticker_of = dict(
            conn.execute(
                "SELECT f.accession, c.ticker FROM filings f JOIN companies c USING (cik)"
            ).fetchall()
        )
        full = dict(conn.execute("SELECT ticker, name FROM companies").fetchall())
        self.names = {t: [n for n in (company_names.get(t), full.get(t)) if n] for t in full}
        self.xbrl = XbrlIndex(conn)

    def zero_span_chunks(self, ids: list[str]) -> set[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT chunk_id FROM xbrl_spans WHERE chunk_id = ANY(%s) AND value = 0",
            (ids,)).fetchall()  # fmt: skip
        return {r[0] for r in rows}

    def xbrl_check(self, claim: dict) -> dict:
        f = figure_value(claim.get("figure"))
        kind = claim_kind(claim["figure"], claim["text"]) if f is not None else None
        if f is None or kind is None:
            return {"status": "not_checked", "period_ok": None}
        phrase = norm(claim["figure"].get("concept") or "")
        tags = concept_tags(claim["figure"].get("concept"), self.phrases)
        base = {"synonym": phrase if tags else None, "tags": tags, "kind": kind,
                "claim_value": str(f.value)}  # fmt: skip
        tickers = {self.ticker_of.get(accession_of(c)) for c in claim["citations"]} - {None}
        if len(tickers) != 1 or not tags:
            why = "no concept" if not tags else "citations span companies"
            return {**base, "status": "no_fact", "period_ok": None, "why": why}
        ticker = tickers.pop()
        period = claim["figure"].get("period")
        ends = period_ends_for(period, ticker, self.filings)
        if not ends:
            return {**base, "status": "no_fact", "period_ok": None, "why": "period unresolved"}
        cited = {accession_of(c) for c in claim["citations"]}
        facts = of_kind(self.xbrl.facts(ticker, tags), kind, period)
        out = classify(Decimal(f.value), cited, ends, facts, self.tol,
                       printed_interval(claim["figure"]))  # fmt: skip
        if out["status"] == "contradiction" and is_change(
            Decimal(f.value), cited, ends, facts, self.tol
        ):
            return {**base, "status": "no_fact", "period_ok": None, "why": "change between periods"}
        return {**base, **out, "period_ends": [e.isoformat() for e in ends]}

    def figure_checks(
        self,
        claims: list[dict],
        given: list[str],
        given_texts: dict[str, str],
        xbrl_enabled: bool = True,
    ) -> list[dict]:
        """Grounding for every claim, XBRL for figure claims: the checks that need
        no model. One dict per claim."""
        grounding = ground_answer(claims, given_texts, self.zero_span_chunks(given))
        out = []
        for c, g in zip(claims, grounding, strict=True):
            k = {"numbers": g["numbers"], "numbers_grounded": g["numbers_grounded"],
                 "numbers_derived": g["numbers_derived"], "unit_ok": g["unit_ok"],
                 "period_stated": g["period_stated"], "xbrl": None,
                 "xbrl_contradiction": False, "period_ok": None}  # fmt: skip
            if c.get("figure"):
                k["citations_supporting"] = g["citations_supporting"]
                x = (self.xbrl_check(c) if xbrl_enabled
                     else {"status": "not_checked", "period_ok": None})  # fmt: skip
                k.update({"xbrl": x, "xbrl_contradiction": x["status"] == "contradiction",
                          "period_ok": x["period_ok"]})  # fmt: skip
                if k["unit_ok"] == "unknown" and x["status"] in ("verified", "restatement"):
                    k["unit_ok"] = True  # the fact within tolerance confirms the scale
            out.append(k)
        return out

    def verify(self, question: str, claims: list[dict], given: list[str], texts: dict[str, str],
               nli_threshold: float | None) -> dict:  # fmt: skip
        """claims_pre (with checks), claims_post, verdict, per-claim xbrl results."""
        pre = copy.deepcopy(claims)
        given_texts = {c: texts[c] for c in given if c in texts}
        figure = self.figure_checks(pre, given, given_texts)
        targets = targets_in(question, self.names)
        for c, f in zip(pre, figure, strict=True):
            cited_tickers = {self.ticker_of.get(accession_of(x)) for x in c["citations"]}
            checks = {
                "citation_valid": bool(c["citations"]) and set(c["citations"]) <= set(given),
                "entity_ok": not targets or (cited_tickers <= targets),
                "entail": None, "entail_by_chunk": None, "citations_supporting": [],
                **f,
            }  # fmt: skip
            prose_check = getattr(self, "prose_check", "nli")
            if not c.get("figure") and prose_check == "nli" and f["numbers"]:
                # PRD 7.5: NLI never scores a claim containing a figure. There
                # is no NLI score to use when generation omitted the object.
                checks["nli_skipped_for_number"] = True
            elif not c.get("figure") and prose_check == "nli" and self.nli is not None:
                cited = [x for x in c["citations"] if x in given_texts]
                scores = self.nli.score([(given_texts[x], c["text"]) for x in cited])
                checks["entail_by_chunk"] = [
                    {"chunk_id": x, "entail": s,
                     "tokens": self.nli.tokens(given_texts[x], c["text"])}
                    for x, s in zip(cited, scores, strict=True)
                ]  # fmt: skip
                checks["entail"] = max(scores) if scores else 0.0
                checks["citations_supporting"] = (
                    [x for x, s in zip(cited, scores, strict=True) if s >= nli_threshold]
                    if nli_threshold is not None else []
                )  # fmt: skip
            elif not c.get("figure") and prose_check == "llm_judge" and f["numbers_grounded"]:
                from api.verify.prose_judge import ProseJudgeError, check_support

                decisions = []
                for chunk_id in c["citations"]:
                    if chunk_id in given_texts:
                        decision = check_support(
                            c["text"], given_texts[chunk_id], self.prose_judge_model
                        )
                        # No verdict, not "unsupported": that would skew faithfulness silently.
                        if decision["error"]:
                            raise ProseJudgeError(
                                f"claim {c.get('claim_id')!r}, chunk {chunk_id}: "
                                f"{decision['error']}"
                            )
                        decisions.append({"chunk_id": chunk_id, **decision})
                    else:
                        decisions.append(
                            {
                                "chunk_id": chunk_id,
                                "supported": False,
                                "error": "citation not available",
                                "model_requested": self.prose_judge_model,
                                "model_served": None,
                                "backend": "opencode_cli",
                            }
                        )
                checks["prose_check"] = "llm_judge"
                checks["prose_by_chunk"] = decisions
                checks["citations_supporting"] = [
                    d["chunk_id"] for d in decisions if d["supported"]
                ]
            c["checks"] = checks
        v, post = verdict(pre, nli_threshold)
        return {"claims_pre": pre, "claims_post": post, "verify_verdict": v}

    def recheck(self, claims_pre: list[dict], given: list[str], texts: dict[str, str],
                xbrl_enabled: bool = True) -> list:  # fmt: skip
        """Stored claims with the model-free checks recomputed; citation validity,
        entity match and every NLI field kept as stored (TRADEOFFS, F-128)."""
        pre = copy.deepcopy(claims_pre)
        given_texts = {c: texts[c] for c in given if c in texts}
        for c, f in zip(
            pre, self.figure_checks(pre, given, given_texts, xbrl_enabled), strict=True
        ):
            if not c.get("figure"):
                f.pop("citations_supporting", None)
            c["checks"].update(f)
        return pre
