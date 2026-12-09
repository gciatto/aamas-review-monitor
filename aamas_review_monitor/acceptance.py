"""Acceptance simulations: what the main track and Findings would take at given cut-offs,
from the reviewers' ratings or from the meta-reviews' recommendations. Arithmetic only: the AC
picks the cut-offs, nothing here suggests a decision."""

import math

MAIN, FINDINGS, REJECT, NONE = "main", "findings", "reject", "none"  # NONE: nothing to go by


def score(paper: dict) -> float | None:
    """The reviewers' mean rating weighted by their confidence (1 when not given)."""
    pairs = [(r["rating"], r.get("confidence") or 1) for r in paper["reviews"]]
    pairs = [(rating, weight) for rating, weight in pairs if rating is not None]
    total = sum(weight for _, weight in pairs)
    return sum(rating * weight for rating, weight in pairs) / total if total else None


def _accepts(recommendation: object) -> bool:
    return "accept" in str(recommendation or "").lower()


def by_reviewers(paper: dict, main_min: float, findings_min: float) -> str:
    """Main track from `main_min` on; else Findings from `findings_min` on, if opted in."""
    value = score(paper)
    if value is None:
        return NONE
    if value >= main_min:
        return MAIN
    opted_in = paper.get("findings_opt_in") != "No"
    return FINDINGS if opted_in and value >= findings_min else REJECT


def by_meta(paper: dict) -> str:
    """What the meta-review recommends: Proceedings first, then Findings."""
    meta = paper.get("meta")
    if not meta:
        return NONE
    if _accepts(meta.get("proceedings")):
        return MAIN
    return FINDINGS if _accepts(meta.get("findings")) else REJECT


def active(snapshot: dict) -> list[dict]:
    """The papers still in the process: not withdrawn nor desk rejected."""
    return [p for p in snapshot["papers"] if p.get("status", "active") == "active"]


def counts(outcomes: list[str]) -> dict[str, int]:
    return {o: outcomes.count(o) for o in (MAIN, FINDINGS, REJECT, NONE)}


def sweep(papers: list[dict], step: float = 0.5) -> list[tuple[float, int]]:
    """For each cut-off from the lowest score to the highest, by `step`: how many papers score
    at least that."""
    scores = [s for p in papers if (s := score(p)) is not None]
    if not scores:
        return []
    cuts = range(math.floor(min(scores) / step), math.floor(max(scores) / step) + 1)
    return [(c * step, sum(s >= c * step for s in scores)) for c in cuts]
