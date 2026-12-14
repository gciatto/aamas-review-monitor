import pytest

from aamas_review_monitor import acceptance, core
from tests.test_checks import paper


def meta(proceedings, findings=None):
    return {"words": 200, "proceedings": proceedings, "findings": findings}


def test_score_weights_ratings_by_confidence():
    p = paper(ratings=(4, 8, 8))
    for r, c in zip(p["reviews"], (4, 1, 1)):
        r["confidence"] = c
    assert acceptance.score(p) == (16 + 8 + 8) / 6
    assert acceptance.score(paper(reviews=0)) is None


def test_reviewers_and_meta_scenarios():
    top, mid, low = (
        paper(1, ratings=(7, 7, 7)),
        paper(2, ratings=(5, 5, 6)),
        paper(3, ratings=(2, 3, 3)),
    )
    assert [acceptance.by_reviewers(p, 6, 5) for p in (top, mid, low)] == [
        "main",
        "findings",
        "reject",
    ]
    mid["findings_opt_in"] = "No"
    assert acceptance.by_reviewers(mid, 6, 5) == "reject"  # opted out of Findings
    assert acceptance.by_reviewers(paper(reviews=0), 6, 5) == "none"
    assert acceptance.by_meta(top) == "none"
    assert acceptance.by_meta(paper(meta=meta("Strong Accept"))) == "main"
    assert acceptance.by_meta(paper(meta=meta("Reject", "Accept"))) == "findings"
    assert acceptance.by_meta(paper(meta=meta("Reject", "Reject"))) == "reject"


def test_sweep_counts_papers_from_each_cut_off():
    papers = [paper(1, ratings=(7, 7, 7)), paper(2, ratings=(5, 6, 6)), paper(3, reviews=0)]
    assert acceptance.sweep(papers) == [(5.5, 2), (6.0, 1), (6.5, 1), (7.0, 1)]
    assert acceptance.sweep([paper(reviews=0)]) == []


def test_sheet_rows_follow_the_spc_else_the_reviewers():
    row = lambda p, issues=(): acceptance.sheet_row(p, list(issues), 17 / 3, 5)  # noqa: E731
    assert row(paper(1, status="Withdrawn")) == [
        1, "None", "N/A", "N/A", "", "None", "Withdrawn", "",
    ]  # fmt: skip
    # no meta-review: the reviewers' weighted mean decides; 5, 6, 6 is just at the cut-off
    assert row(paper(2, ratings=(5, 6, 6))) == [
        2, "None", "Pending", "Proceedings", "", "None", "Open", "Chase SPC for the meta-review",
    ]  # fmt: skip
    # the SPC decides; accepted although the PCs' relaxed rule rejects it
    _, issue, spc, ac, concern, discussion, status, _ = row(
        paper(3, ratings=(4, 6, 7), meta=meta("Accept")), [("disagreement", "ratings [4, 6, 7]")]
    )
    assert (issue, spc, ac, discussion, status) == (
        "Scientific disagreement", "Proceedings", "Proceedings", "Written clarification",
        "To discuss",
    )  # fmt: skip
    assert concern == (
        "ratings [4, 6, 7]; Proceedings although the PCs' relaxed rule rejects it (ratings [4, 6, 7])"
    )
    # the SPC rejects what the reviewers would take: borderline
    r = row(paper(5, ratings=(7, 7, 7), meta=meta("Reject", "Reject")))
    assert r[1:5] == [
        "Borderline",
        "Reject",
        "Reject",
        "SPC Reject, reviewers Proceedings (score 7.00)",
    ]
    # opted out: never Findings, and the SPC is asked to fix it
    p = paper(4, ratings=(3, 3, 4), meta=meta("Reject", "Accept"))
    p["findings_opt_in"] = "No"
    r = row(p, [("findings_consistency", "Findings accept, but opted out")])
    assert r[1:4] == ["Procedural issue", "Reject", "Reject"]
    assert r[7] == "Ask SPC to drop the Findings accept (authors opted out)"
    assert acceptance.relaxed(paper(ratings=(5, 6, 6))) and not acceptance.relaxed(
        paper(ratings=(5, 5, 7))
    )


def test_off_area_papers_are_rejected_and_discussed_only_when_otherwise_accepted():
    result = {"shares": {"GAAI": 0.1, "HAI": 0.25, "LEARN": 0.6, "SIM": 0.05}}
    why = acceptance.misfit("GAAI", result, None)
    assert why == "better suited to LEARN (60%), HAI (25%) than GAAI (10%)"
    assert acceptance.misfit("LEARN", result, None) is None
    assert acceptance.misfit("LEARN", result, "GAAI") == "labelled GAAI by the AC, not LEARN"
    assert acceptance.misfit("GAAI", result, "GAAI") is None  # the AC's label wins
    assert acceptance.misfit("GAAI", None, None) is None  # not scored: nothing to say
    row = lambda p: acceptance.sheet_row(p, [], 17 / 3, 5, why)  # noqa: E731
    # accepted by the SPC and the reviewers: rejected for the area, to discuss
    _, issue, spc, ac, concern, discussion, status, _ = row(
        paper(1, ratings=(6, 6, 7), meta=meta("Accept"))
    )
    assert (issue, spc, ac, discussion, status) == (
        "Other", "Proceedings", "Reject", "Written clarification", "To discuss",
    )  # fmt: skip
    assert concern == (
        f"{why}; rejected for the area although SPC recommends Proceedings, reviewers' score "
        "6.33 gives Proceedings, the PCs' relaxed rule accepts it"
    )
    # nothing would accept it: the area noted, no discussion
    assert row(paper(2, ratings=(3, 3, 4), meta=meta("Reject", "Reject")))[1:] == [
        "Other", "Reject", "Reject", why, "None", "Resolved", "",
    ]  # fmt: skip


PANGRAM = """paper_id,base_paper_id,document_type,prediction,ai_percent,confidence,headline
Paper-1,1,full_paper,AI,99.4,High,"AI, mostly"
1,1,abstract,Mixed,,Low,x
Paper-x,x,full_paper,AI,100,High,no number
"""


def test_pangram_verdicts_by_paper_and_document_later_files_win(tmp_path):
    old, new = tmp_path / "a.csv", tmp_path / "b.csv"
    old.write_text(PANGRAM)
    new.write_text("base_paper_id,document_type,prediction,confidence\n1,abstract,Human,High\n")
    assert acceptance.pangram([old]) == {
        1: {"full_paper": ("AI", "High", 99.4), "abstract": ("Mixed", "Low", None)}
    }
    assert acceptance.pangram([old, new])[1]["abstract"] == ("Human", "High", None)


def test_the_acs_preference_decides_and_weak_or_disputed_ones_are_borderline(capsys):
    from aamas_review_monitor import __main__ as cli

    p = paper(1, ratings=(7, 7, 7), meta=meta("Accept"))
    row = lambda pref, why=None: acceptance.sheet_row(p, [], 17 / 3, 5, why, pref)  # noqa: E731
    assert row("main")[1:4] == ["None", "Proceedings", "Proceedings"]
    assert row("weak_findings")[3:5] == [
        "Findings", "AC prefers Findings, SPC Proceedings; AC's preference for Findings is weak",
    ]  # fmt: skip
    assert row("main", "labelled LEARN by the AC, not GAAI")[3] == "Proceedings"  # not the area
    noted = acceptance.sheet_row(p, [], 17 / 3, 5, None, "main", "strong rebuttal")
    assert noted[1] == "None" and noted[4] == "AC: strong rebuttal" and noted[5] == "None"
    cli.main(["prefer", "weak_main", "1", "2"])
    cli.main(["prefer", "none", "2"])
    assert core.preferences() == {1: "weak_main"}
    assert capsys.readouterr().out.splitlines()[-1] == "#1  weak_main"


def test_preferences_import_from_main_and_findings_votes(tmp_path, capsys):
    from aamas_review_monitor import __main__ as cli

    rows = [["paper_id", "main", "findings", "notes"], ["1", "accept", "reject", "x"]]
    rows += [
        ["2", "weak_accept", "accept"],
        ["3", "borderline", "weak_accept"],
        ["4", "weak_reject", "opted_out"],
    ]
    assert acceptance.from_votes(rows) == {
        1: "main", 2: "weak_main", 3: "weak_findings", 4: "reject",
    }  # fmt: skip
    file = tmp_path / "votes.csv"
    file.write_text("paper_id,main,findings,Why\n5,Reject,Accept,too narrow\n7,accept,,\n")
    cli.main(["prefer", "--csv", str(file), "--notes-column", "why"])
    assert core.preferences() == {5: "findings", 7: "main"}
    assert core.notes() == {5: "too narrow"}
    assert "1 notes from" in capsys.readouterr().out
    cli.main(["prefer"])
    assert "#5  findings  too narrow" in capsys.readouterr().out
    file.write_text("id,motivation\n5,rebuttal\n8,weak\n")
    cli.main(["prefer", "--csv", str(file), "--notes-only", "--notes-column", "motivation"])
    assert core.notes() == {5: "rebuttal", 8: "weak"}
    assert core.preferences() == {5: "findings", 7: "main"}  # kept
    file.write_text("paper_id,main,findings\n6,maybe,accept\n")
    with pytest.raises(SystemExit, match="'maybe' is none of"):
        cli.main(["prefer", "--csv", str(file)])
    assert core.preferences() == {5: "findings", 7: "main"}  # nothing imported
