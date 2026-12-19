"""Acceptance simulations: what the main track and Findings would take at given cut-offs,
from the reviewers' ratings or from the meta-reviews' recommendations; and the PCs' AC
spreadsheet, filled by fixed rules from the AC's cut-offs and area. Arithmetic only: the AC
picks the cut-offs and the area, and reviews the spreadsheet before sharing it."""

import csv
import math
from pathlib import Path
from typing import IO

from aamas_review_monitor import areas

MAIN, FINDINGS, REJECT, NONE = "main", "findings", "reject", "none"  # NONE: nothing to go by
# The AC's own preference per paper: a weak one counts as its outcome, flagged as borderline
PREFERENCES = (MAIN, "weak_main", FINDINGS, "weak_findings", REJECT)


VOTES = ("accept", "weak_accept", "borderline", "weak_reject", "opted_out", "reject", "")


def from_votes(rows: list[list[str]]) -> dict[int, str]:
    """Preferences from rows of (paper number, main vote, findings vote), each vote accept,
    weak_accept, borderline, weak_reject, opted_out (the last three as reject) or reject: main if accepted there, else Findings, else reject; a header row
    (no number in the first cell) is skipped. Raises ValueError on any other vote."""
    found = {}
    for row in rows:
        if not row or not row[0].strip().isdigit():
            continue
        number, *votes = (cell.strip().lower() for cell in row[:3])
        votes += [""] * (2 - len(votes))
        if bad := [v for v in votes if v not in VOTES]:
            raise ValueError(f"#{number}: {bad[0]!r} is none of {', '.join(VOTES[:-1])}")
        main, findings = votes
        weak = lambda v: "weak_" if v == "weak_accept" else ""  # noqa: E731
        found[int(number)] = (
            weak(main) + MAIN
            if main.endswith("accept")
            else weak(findings) + FINDINGS
            if findings.endswith("accept")
            else REJECT
        )
    return found


def notes_from(rows: list[list[str]], column: str) -> dict[int, str] | None:
    """The non-empty cells of the column named `column` in the header row (case ignored), by
    paper number (first cell); None without such a column."""
    header = [cell.strip().lower() for cell in rows[0]] if rows else []
    if column.lower() not in header:
        return None
    at = header.index(column.lower())
    return {
        int(row[0]): row[at].strip()
        for row in rows[1:]
        if row and row[0].strip().isdigit() and len(row) > at and row[at].strip()
    }


def preferred(choice: str | None) -> str:
    """The outcome of the AC's preference (NONE without one)."""
    return choice.removeprefix("weak_") if choice else NONE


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


def pangram(files: list[Path]) -> dict[int, dict[str, tuple[str, str, float | None]]]:
    """Pangram's (prediction, confidence, AI percent or None) per paper number and document type ("full_paper",
    "abstract"), from the PCs' CSV exports of its results; later files win."""
    found: dict[int, dict[str, tuple[str, str, float | None]]] = {}
    for file in files:
        with file.open(newline="", encoding="utf-8-sig") as rows:
            for row in csv.DictReader(rows):
                number = (row.get("base_paper_id") or "").strip()
                if number.isdigit():
                    try:
                        share: float | None = float(row.get("ai_percent") or "")
                    except ValueError:
                        share = None
                    verdict = (row.get("prediction") or "?", row.get("confidence") or "?", share)
                    found.setdefault(int(number), {})[row.get("document_type") or ""] = verdict
    return found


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


def misfit(mine: str, result: dict | None, label: str | None) -> str | None:
    """Why the paper belongs to another area than `mine`, or None: the AC's label if given,
    else the areas with a larger share than `mine`, best first; None without either."""
    if label:
        return None if label == mine else f"labelled {label} by the AC, not {mine}"
    if not result:
        return None
    shares = result["shares"]
    better = [c for c in areas.ranking(result) if shares[c] > shares[mine]]
    if not better:
        return None
    listed = ", ".join(f"{c} ({shares[c]:.0%})" for c in better)
    return f"better suited to {listed} than {mine} ({shares[mine]:.0%})"


def sheet_row(
    paper: dict,
    issues: list,
    main_min: float,
    findings_min: float,
    off_area: str | None = None,
    preference: str | None = None,
    note: str | None = None,
) -> list:
    """One row of the PCs' spreadsheet, by fixed rules: the AC's `preference` when given, else
    Reject when `off_area` (why the paper belongs to another area), else the SPC's
    recommendation when there is a meta-review, else the reviewers' at the cut-offs; `issues`
    are the paper's (code, message) pairs from the checks. With a `preference`, the concern is
    the AC's `note` (why they prefer it) and the status Resolved; without, the concerns found
    and To discuss."""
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
    # what would accept the paper, but for its area
    elsewhere = [f"SPC recommends {spc}"] if meta in (MAIN, FINDINGS) else []
    if ours in (MAIN, FINDINGS):
        elsewhere.append(f"reviewers' score {score(paper):.2f} gives {SHEET_LABELS[ours]}")
    if relaxed(paper):
        elsewhere.append("the PCs' relaxed rule accepts it")
    concerns = {"Other": [off_area] if off_area else []}
    if preference:
        ac = SHEET_LABELS[preferred(preference)]
    elif off_area:
        ac = "Reject"
        if elsewhere:
            concerns["Other"].append(f"rejected for the area although {', '.join(elsewhere)}")
    concerns |= {name: [m for c, m in issues if c in codes] for name, codes in SHEET_ISSUES}
    borderline = []
    if NONE not in (meta, ours) and meta != ours:
        borderline.append(f"SPC {spc}, reviewers {SHEET_LABELS[ours]} (score {score(paper):.2f})")
    if preference and meta != NONE and preferred(preference) != meta:
        borderline.append(f"AC prefers {ac}, SPC {spc}")
    if preference and preference.startswith("weak_"):
        borderline.append(f"AC's preference for {ac} is weak")
    if ac in ("Proceedings", "Findings") and not relaxed(paper):
        ratings = sorted(r["rating"] for r in paper["reviews"] if r["rating"] is not None)
        borderline.append(f"{ac} although the PCs' relaxed rule rejects it (ratings {ratings})")
    concerns["Borderline"] = borderline
    issue = next((name for name, found in concerns.items() if found), "None")
    clarify = concerns["Procedural issue"] or borderline or (off_area and elsewhere)
    # the area alone, when nothing would accept the paper, needs no discussion
    others = any(found for name, found in concerns.items() if name != "Other")
    actions = ["Chase SPC for the meta-review"] if meta == NONE else []
    actions += [SHEET_ACTIONS[c] for c, _ in issues if c in SHEET_ACTIONS]
    return [
        paper["number"],
        issue,
        spc,
        ac,
        (note or "") if preference else "; ".join(m for found in concerns.values() for m in found),
        "Written clarification" if clarify else "Information only" if others else "None",
        "Resolved" if preference else "To discuss",
        "; ".join(dict.fromkeys(actions)),
    ]


def write_sheet(
    snapshot: dict,
    issues: list,
    cuts: tuple[float, float],
    file: IO[str],
    off_area: dict[int, str] | None = None,
    preferences: dict[int, str] | None = None,
    notes: dict[int, str] | None = None,
) -> None:
    """All the snapshot's papers by number, as rows of the PCs' spreadsheet; `issues` are the
    checks' Issue tuples, ignored ones left out; `off_area`: why papers belong elsewhere;
    `preferences` and `notes`: the AC's own, by paper."""
    found: dict[int, list] = {}
    for i in issues:
        found.setdefault(i.number, []).append((i.code, i.message))
    writer = csv.writer(file)
    writer.writerow(SHEET_HEADER)
    for p in sorted(snapshot["papers"], key=lambda p: p["number"]):
        number = p["number"]
        why, mine = (off_area or {}).get(number), (preferences or {}).get(number)
        said = (notes or {}).get(number)
        writer.writerow(sheet_row(p, found.get(number, []), *cuts, why, mine, said))
