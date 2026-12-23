"""cost_per_query (F-134; TRADEOFFS). Pure.

Per item: every model call made to answer it (router, generator and prose support
judge; the separate answer-correctness judge is eval-only and excluded), each call's
input, output, cache-read and cache-creation tokens priced from eval/pricing.yaml.
cost_per_query is the mean over items. Eval reports price every backend at list
prices, so on a backend with no per-query bill it is an estimate, not a charge
(`COST_BASIS`). A served answer on such a backend shows no price (`unpriced_backend`).
A model without a price, or a call whose tokens were not recorded, makes the cost
pending, never a guess.
"""

from __future__ import annotations

KINDS = (("input_tokens", "input"), ("output_tokens", "output"),
         ("cache_read_tokens", "cache_read"), ("cache_creation_tokens", "cache_write"))  # fmt: skip
UNPRICED_NA = "cost n/a (no per-query price)"
COST_BASIS = "API list prices (eval/pricing.yaml) on recorded tokens; not a bill"


def calls(r: dict) -> list[tuple[str | None, dict | None]]:
    """(model served, usage) per model call made for the item."""
    out = []
    router = r.get("router")
    if router is not None:
        out.append((router.get("model_served"), router.get("usage")))
    if r.get("model_served") is not None or r.get("usage") is not None:
        out.append((r.get("model_served"), r.get("usage")))
    for claim in r.get("claims_pre") or []:
        for decision in (claim.get("checks") or {}).get("prose_by_chunk") or []:
            if decision.get("error") == "citation not available":
                continue  # no call was made
            usage = {k: decision.get(k) for k, _ in KINDS}
            if any(usage[k] is None for k in ("input_tokens", "output_tokens")):
                usage = None
            # The judge client does not attest a served model; price what was requested.
            model = decision.get("model_served") or decision.get("model_requested")
            model = model and model.rpartition("/")[2]  # requested ids carry the provider
            out.append((model, usage))
    return out


def tokens(results: list[dict]) -> dict:
    total = {k: 0 for k, _ in KINDS}
    for r in results:
        for _, usage in calls(r):
            for k, _ in KINDS:
                total[k] += (usage or {}).get(k) or 0
    return total


def call_cost(
    model: str | None, usage: dict | None, prices: dict
) -> tuple[float | None, str | None]:
    if usage is None:
        return None, "pending: call tokens not recorded"
    if not model:
        return None, "pending: model served was not recorded"
    price = prices.get(model or "")
    if price is None:
        return None, f"pending: no price for {model}"
    total = 0.0
    for k, p in KINDS:
        n = usage.get(k) or 0
        if n and price.get(p) is None:
            return None, f"pending: no {p} price for {model}"
        total += n * (price.get(p) or 0.0) / 1e6
    return total, None


def cost_per_query(results: list[dict], prices: dict, unpriced_backend: bool):
    """Mean USD per item, or the reason it cannot be computed."""
    if unpriced_backend:
        return UNPRICED_NA
    if not results:
        return None
    per_item = []
    for r in results:
        item = 0.0
        for model, usage in calls(r):
            c, why = call_cost(model, usage, prices)
            if why:
                return why
            item += c
        per_item.append(item)
    return sum(per_item) / len(per_item)
