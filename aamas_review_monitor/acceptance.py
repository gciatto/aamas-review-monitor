"""Acceptance simulations: what the main track and Findings would take at given cut-offs,
from the reviewers' ratings or from the meta-reviews' recommendations. Arithmetic only: the AC
picks the cut-offs, nothing here suggests a decision."""

import csv
import math
from typing import IO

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
    value = round(value, 2)  # as shown: a cut-off of 5.67 takes ratings 5, 6, 6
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


def relaxed(paper: dict) -> bool:
    """The PCs' relaxed scenario: at most one rating of 5, all others 6 or more."""
    ratings = [r["rating"] for r in paper["reviews"] if r["rating"] is not None]
    return bool(ratings) and min(ratings) >= 5 and sum(r < 6 for r in ratings) <= 1


# The PCs' AC spreadsheet: columns E-K, with their fixed values
SHEET_HEADER = (
    "Paper ID", "Issue", "SPC recommendation", "AC preliminary recommendation",
    "Main concern / question for PCs", "Discussion needed?", "Status", "Next action / follow-up",
)  # fmt: skip
SHEET_LABELS = {MAIN: "Proceedings", FINDINGS: "Findings", REJECT: "Reject"}
# Issue values by priority, with the check codes behind each
SHEET_ISSUES = (
    ("Procedural issue", {"missing_meta_review", "missing_recommendation", "findings_consistency"}),
    ("Scientific disagreement", {"disagreement", "meta_vs_ratings"}),
    ("Review quality", {
        "short_review", "recycled_review", "review_chatbot_phrases", "review_marker_words",
        "low_confidence",
    }),
)  # fmt: skip
SHEET_ACTIONS = {
    "missing_recommendation": "Ask SPC to set the missing recommendation",
    "findings_consistency": "Ask SPC to drop the Findings accept (authors opted out)",
}


def sheet_row(paper: dict, issues: list, main_min: float, findings_min: float) -> list:
    """One row of the PCs' spreadsheet, by fixed rules: the SPC's recommendation when there is
    a meta-review, else the reviewers' at the cut-offs; `issues` are the paper's (code,
    message) pairs from the checks."""
    status = paper.get("status", "active")
    if status != "active":
        done = "Desk rejected" if status == "Desk_Rejected" else "Withdrawn"
        return [paper["number"], "None", "N/A", "N/A", "", "None", done, ""]
    opted_out = paper.get("findings_opt_in") == "No"
    meta = by_meta(paper)
    if meta == FINDINGS and opted_out:  # not on offer in the sheet: flagged by the checks
        meta = REJECT
    ours = by_reviewers(paper, main_min, findings_min)
    spc = "Pending" if meta == NONE else SHEET_LABELS[meta]
    ac = SHEET_LABELS.get(meta if meta != NONE else ours, "Undecided")
    concerns = {name: [m for c, m in issues if c in codes] for name, codes in SHEET_ISSUES}
    borderline = []
    if NONE not in (meta, ours) and meta != ours:
        borderline.append(f"SPC {spc}, reviewers {SHEET_LABELS[ours]} (score {score(paper):.2f})")
    if ac in ("Proceedings", "Findings") and not relaxed(paper):
        ratings = sorted(r["rating"] for r in paper["reviews"] if r["rating"] is not None)
        borderline.append(f"{ac} although the PCs' relaxed rule rejects it (ratings {ratings})")
    concerns["Borderline"] = borderline
    issue = next((name for name, found in concerns.items() if found), "None")
    clarify = concerns["Procedural issue"] or borderline
    discussion = "Information only" if issue != "None" else "None"
    actions = ["Chase SPC for the meta-review"] if meta == NONE else []
    actions += [SHEET_ACTIONS[c] for c, _ in issues if c in SHEET_ACTIONS]
    return [
        paper["number"],
        issue,
        spc,
        ac,
        "; ".join(m for found in concerns.values() for m in found),
        "Written clarification" if clarify else discussion,
        "To discuss" if clarify else "Open" if meta == NONE else "Resolved",
        "; ".join(dict.fromkeys(actions)),
    ]


def write_sheet(snapshot: dict, issues: list, cuts: tuple[float, float], file: IO[str]) -> None:
    """All the snapshot's papers by number, as rows of the PCs' spreadsheet; `issues` are the
    checks' Issue tuples, ignored ones left out."""
    found: dict[int, list] = {}
    for i in issues:
        found.setdefault(i.number, []).append((i.code, i.message))
    writer = csv.writer(file)
    writer.writerow(SHEET_HEADER)
    for p in sorted(snapshot["papers"], key=lambda p: p["number"]):
        writer.writerow(sheet_row(p, found.get(p["number"], []), *cuts))
