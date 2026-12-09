from aamas_review_monitor import acceptance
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
