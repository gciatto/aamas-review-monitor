import json
from types import SimpleNamespace as NS

from aamas_review_monitor.resources import FILE_CONFIG

from aamas_review_monitor.collector import fetch, summarize

VENUE = "ifaamas.org/AAMAS/2027/Conference"
SUB = f"{VENUE}/Submission"
CONFIG = json.loads(FILE_CONFIG.read_text(encoding="utf-8"))
NOV_1 = 1793491200000  # 2026-11-01T00:00:00Z, in OpenReview's milliseconds


def reply(kind, sig, readers=(), id=None, replyto=None, **content):
    return {
        "id": id,
        "replyto": replyto,
        "readers": [f"{SUB}7/{r}" if "/" not in r else r for r in readers],
        "invitations": [f"{SUB}7/-/{kind}"],
        "signatures": [f"{SUB}7/{sig}"],
        "content": {k: {"value": v} for k, v in content.items()},
        "cdate": NOV_1,
        "tmdate": NOV_1 + 2 * 86400000,
    }


class FakeClient:
    """Mimics the openreview-py v2 calls the app makes; no network, records messages."""

    profile = NS(id="~Sac_Chair1")

    def __init__(self):
        self.messages = []
        self.downloads = []
        self.comments = []

    def get_group(self, id):
        return NS(content={"area_chairs_name": {"value": "Area_Chairs"}})

    def get_all_groups(self, member=None, prefix=None):
        if member:  # SAC on 7; also reviewer of 70, which must be ignored
            return [NS(id=f"{SUB}7/Senior_Area_Chairs"), NS(id=f"{SUB}70/Reviewers")]
        assert prefix == f"{SUB}7/"
        return [
            NS(id=f"{SUB}7/Area_Chairs", members=[f"{SUB}7/Area_Chair_9jqi"]),
            NS(id=f"{SUB}7/Area_Chair_9jqi", members=["~Spc_One1"]),
            NS(id=f"{SUB}7/Reviewers", members=[f"{SUB}7/Reviewer_aB3x", "~Rev_B1", "~Rev_C1"]),
            NS(id=f"{SUB}7/Reviewer_aB3x", members=["~Rev_A1"], cdate=NOV_1),
            NS(id=f"{SUB}7/Reviewer_hidden", members=[]),
        ]

    def get_all_notes(self, invitation, details):
        assert invitation == f"{VENUE}/-/Submission" and details == "replies"
        replies = [
            reply(
                "Official_Review",
                "Reviewer_aB3x",
                rating_proceedings="6: weak accept",
                confidence=4,
                summary="word " * 200,
            ),
            reply("Official_Review", "Reviewer_hidden", rating_proceedings=3, summary="short"),
            reply("Meta_Review", "Area_Chair_9jqi", metareview="fine"),
            reply("Official_Comment", "Area_Chair_9jqi", comment="please discuss"),
        ]
        content = {
            "title": {"value": "A Paper"},
            "pdf": {"value": "/pdf/v1.pdf"},
            "findings_of_AAMAS_2027": {"value": "No"},
            "venueid": {"value": f"{VENUE}/Submission"},
        }
        return [
            NS(id="abc", number=7, content=content, details={"replies": replies}),
            NS(id="x", number=70, content={}, details=None),
        ]

    def get_attachment(self, field_name, id):
        self.downloads.append((field_name, id))
        return b"%PDF"

    def post_message(self, *args, **kwargs):
        self.messages.append((args, kwargs))

    def post_note_edit(self, invitation, signatures, note):
        self.comments.append((invitation, signatures, note))


def test_fetch_and_summarize_keep_only_process_metadata():
    (record,) = fetch(FakeClient(), CONFIG)
    assert record["number"] == 7 and record["content"]["title"]["value"] == "A Paper"
    summary = summarize(record, CONFIG)
    for review in summary["reviews"]:
        assert len(review.pop("fingerprint")) == 32
    assert summary == {
        "number": 7,
        "url": "https://openreview.net/forum?id=abc",
        "status": "active",
        "findings_opt_in": "No",
        "spcs": ["~Spc_One1"],
        "reviewers": ["~Rev_A1", "~Rev_B1", "~Rev_C1"],
        "assigned": {"~Rev_A1": "2026-11-01"},
        "reviews": [
            {
                "reviewer": "~Rev_A1",
                "name": "Reviewer_aB3x",
                "rating": 6,
                "confidence": 4,
                "words": 203,
                "created": "2026-11-01",
                "modified": "2026-11-03",
                "phrases": [],
                "markers": {},
                "acknowledged": False,
            },
            {
                "reviewer": f"{SUB}7/Reviewer_hidden",
                "name": "Reviewer_hidden",
                "rating": 3,
                "confidence": None,
                "words": 1,
                "created": "2026-11-01",
                "modified": "2026-11-03",
                "phrases": [],
                "markers": {},
                "acknowledged": False,
            },
        ],
        "meta_review": True,
        "meta": {
            "words": 1,
            "proceedings": None,
            "findings": None,
            "mentions_rebuttal": False,
        },
        "comments": 1,
        "posts": [
            {
                "who": "~Spc_One1",
                "role": "spc",
                "date": "2026-11-01",
                "unanswered": False,
                "to_authors": False,
            }
        ],
        "rebuttal": None,
    }


def test_comments_for_the_sacs_only_are_unanswered_until_a_sac_replies():
    (record,) = fetch(FakeClient(), CONFIG)
    chairs = ("Senior_Area_Chairs", "Area_Chairs", f"{VENUE}/Program_Chairs")
    record["replies"] = [
        reply("Official_Comment", "Area_Chair_9jqi", chairs, "c1", comment="to the SAC"),
        reply("Official_Comment", "Reviewer_aB3x", chairs, "c2", comment="to the chairs"),
        reply("Official_Comment", "Area_Chair_9jqi", (*chairs, "Reviewers"), "c3", comment="all"),
        reply("Official_Comment", "Senior_Area_Chairs", chairs, "c4", comment="from the SAC"),
        reply("Official_Comment", "Senior_Area_Chairs", chairs, "c5", "c2", comment="answer"),
    ]
    posts = summarize(record, CONFIG)["posts"]
    assert [p["unanswered"] for p in posts] == [True, False, False, False, False]
    assert [p["role"] for p in posts] == ["spc", "reviewer", "spc", "sac", "sac"]


def test_acknowledgements_visibility_and_rebuttal_mentions():
    (record,) = fetch(FakeClient(), CONFIG)
    committee = ("Senior_Area_Chairs", "Area_Chairs", "Reviewers")
    record["replies"] = [
        reply("Official_Review", "Reviewer_aB3x", acknowledgement="Yes", review="ok"),
        reply("Official_Comment", "Reviewer_aB3x", committee, comment="fine"),
        reply("Official_Comment", "Area_Chair_9jqi", (*committee, "Authors"), comment="oops"),
        reply("Official_Comment", "Reviewer_aB3x", comment="oops") | {"readers": ["everyone"]},
        reply("Official_Comment", "Authors", (*committee, "Authors"), comment="ours"),
        reply("Meta_Review", "Area_Chair_9jqi", metareview="The authors' response helped."),
        reply("Rebuttal", "Authors", rebuttal="thanks"),
    ]
    summary = summarize(record, CONFIG)
    assert [r["acknowledged"] for r in summary["reviews"]] == [True]
    assert [p["to_authors"] for p in summary["posts"]] == [False, True, True, False]
    assert summary["meta"]["mentions_rebuttal"]
    assert summary["rebuttal"] == "2026-11-03"  # the last edit
