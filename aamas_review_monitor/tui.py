"""Textual front end: the same checks and report as the CLI, as a filterable, sortable table."""

import csv
import logging
import math
import os
import textwrap
from collections import Counter
import webbrowser
from collections.abc import Callable, Iterable
from datetime import date
from functools import partial, wraps
from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult, SuspendNotSupported, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    Select,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
)

from aamas_review_monitor import (
    acceptance,
    areas,
    core,
    documents,
    logger,
    models,
    outreach,
    papers,
    reviewing,
)
from aamas_review_monitor.checks import (
    GREEN,
    ICONS,
    RED,
    YELLOW,
    Issue,
    green_rows,
    legend,
    matches,
    phase,
    summary,
)
from aamas_review_monitor.collector import replies
from aamas_review_monitor.screens import (
    Actions,
    Attachment,
    Busy,
    CommentForm,
    DialogLog,
    Email,
    Legend,
    Login,
    Marks,
    NoteForm,
    Paper,
    Review,
    Templates,
    details,
    reached_lines,
    sent_lines,
)

IGNORED, GRAY = "⚪", "grey50"  # how ignored issues look
RANKS = {ICONS[RED]: 0, ICONS[YELLOW]: 1, ICONS[GREEN]: 2, IGNORED: 3}
MARK = "✔"
REVIEWS = "reviews"  # the review rubric's row in the Rubrics tab
Job = Callable[[Any, Callable[[int, int], None]], Any]  # (client, progress) -> result


# The command palette (ctrl+p): (title, help ending with the key, action), the same actions
# as the key bindings. Actions on papers apply to the papers of the marked issues, else to the
# selected one; emails and comments list only the marked issues.
COMMANDS = [
    ("Sync with OpenReview", "Fetch papers, reviews and a new snapshot  [s]", "sync"),
    ("Reload", "Re-read the cached snapshots and results  [r]", "reload"),
    ("Filter", "By SPC, #paper, issue text or color  [f]", "focus('filter')"),
    ("Show or hide green papers", "Papers without issues  [g]", "toggle_green"),
    ("Only issues never sent, or all", "Issues no comment or email listed yet  [n]", "toggle_unsent"),
    ("Ignore or count again", "The marked issues, else the selected one: gray, uncounted, left out of emails and comments  [x]", "ignore"),
    ("Mark or unmark", "The selected issue (or SPC's, or paper's issues; Reviews: review; Acceptance: paper), to act on several at once  [space]", "mark"),
    ("Mark all shown", "Every issue shown; if all are marked, clears the marks  [*]", "mark_all"),
    ("Mark by color, check or sent status", "The shown issues matching the chosen options, or none  [+]", "mark_some"),
    ("Actions", "What can be done on the marked papers or SPCs, else on the selected one  [a]", "actions"),
    ("Paper details", "Metadata, checks, anonymous reviews of the selected paper  [d]", "details"),
    ("Open on OpenReview", "The selected paper's forum (Reviews tab: the review), in the browser, from any tab listing papers  [o]", "open"),
    ("Open the PDF", "The selected paper's PDF in your default viewer, downloading it if needed  [v]", "view_pdf"),
    ("Open the paper's folder", "Where its data is kept: record, PDF, supplementary, text, results  [w]", "folder"),
    ("PDF", "One paper: path, text, open; marked papers: download the missing ones  [p]", "download('field_pdf')"),
    ("Supplementary material: file tree", "One paper: path, file tree, open; marked papers: download  [u]", "download('field_supplementary')"),
    ("Inspect", "Document checks, downloading what is missing  [i]", "inspect"),
    ("Templated email", "From a template, to SPCs (SPCs tab) or to the papers' people  [m]", "mail"),
    ("Comment", "Post each paper's issues on its forum (one paper: editable)  [c]", "comment"),
    ("Email", "Free-form, to reviewers, late reviewers or SPCs, one message per paper  [e]", "email"),
    ("Score areas or reviews", "Each paper's share of each area, choosing what to embed (Areas tab); each review against the review rubric (Reviews tab)  [k]", "score_areas"),
    ("Show or hide areas", "Which areas the Areas tab shows  [h]", "hide_areas"),
    ("Label the paper's area", "The area you judge right for the selected paper (Areas tab)  [b]", "label_area"),
    ("Confirm the best area", "Label the selected paper with its best area (Areas tab)  [y]", "confirm_area"),
    ("Save the rubric", "Check and save the edited rubric, then show what it changed (Rubrics tab)  [ctrl+s]", "save_rubric"),
    ("Revert the rubric", "Drop the unsaved edits of the rubric (Rubrics tab)  [ctrl+r]", "revert_rubric"),
    ("Spreadsheet CSV", "The PCs' AC spreadsheet (columns E-K) at the typed cut-offs, or the columns you pick of the table, title, abstract, authors, review history, paper text (Acceptance tab)  [z]", "export_sheet"),
    ("Switch tab", "Papers, SPCs, History, Areas, Reviews, Rubrics, Acceptance  [t]", "switch_tab"),
    ("Legend", "What each check verifies, with the current thresholds  [l]", "legend"),
]  # fmt: skip
# Your preference, by key: 1-5 in acceptance.PREFERENCES's order, 0 removes it
PREFERENCE_KEYS = {
    **{str(i): c for i, c in enumerate(acceptance.PREFERENCES, 1)},
    "0": "none",
}
COMMANDS += [
    (
        f"Prefer {c.replace('_', ' ')}" if c != "none" else "Remove your preference",
        f"For the marked papers, else the selected one (Acceptance tab)  [{key}]",
        f"prefer('{c}')",
    )
    for key, c in PREFERENCE_KEYS.items()
]


# Actions that work on the main screen's tabs, so only while it is on screen
TABLE_ACTIONS = {a.split("(")[0] for _, _, a in COMMANDS}
# Which of them each tab offers (keys, footer and command palette); the rest work everywhere
TAB_ACTIONS = {
    "papers": {
        "focus", "mark", "mark_all", "mark_some", "actions", "toggle_green", "ignore",
        "toggle_unsent", "details", "open", "view_pdf", "folder", "download", "inspect", "mail",
        "comment", "email",
    },
    "spcs-tab": {"mark", "mark_all", "mark_some", "actions", "mail", "open"},
    "history-tab": set(),
    "areas-tab": {"score_areas", "hide_areas", "label_area", "confirm_area", "open"},
    "scores-tab": {"score_areas", "mark", "comment", "open"},
    "rubrics-tab": {"save_rubric", "revert_rubric"},
    "acceptance-tab": {"export_sheet", "open", "mark", "mark_all", "prefer"},
}  # fmt: skip
EVERYWHERE = TABLE_ACTIONS - set().union(*TAB_ACTIONS.values())  # sync, legend, tab, reload
# What the action menu offers, per tab
MENU = {
    "papers": [
        "details", "open", "view_pdf", "folder", "download('field_pdf')", "download('field_supplementary')",
        "inspect", "mail", "comment", "email",
    ],
    "spcs-tab": ["mail"],
}  # fmt: skip


def mounted(handler: Callable) -> Callable:
    """Skips a panel handler while the main screen is being built or torn down: Textual may
    deliver resize and row-highlight messages then, when the widgets they update are missing,
    and an exception in a handler would close the app."""

    @wraps(handler)
    def guarded(self: "Monitor", *args: Any) -> None:
        try:
            handler(self, *args)
        except NoMatches:
            pass

    return guarded


def numbered(numbers: list[int]) -> str:
    shown = ", ".join(f"#{n}" for n in numbers[:8]) + (", …" if len(numbers) > 8 else "")
    return f"paper #{numbers[0]}" if len(numbers) == 1 else f"{len(numbers)} papers ({shown})"


class Monitor(App):
    TITLE = "AAMAS Review Monitor"
    # Actions on papers apply to those of the marked issues (space, *), else to the selected one; the
    # footer shows the few keys needed to get anywhere, the menu (a) the rest with their keys
    BINDINGS = [
        # in footer order: what is used most comes first, as narrow terminals cut the tail
        ("f", "focus('filter')", "Filter"),
        ("space", "mark", "Mark"),
        ("asterisk", "mark_all", "Mark all"),
        ("plus", "mark_some", "Mark…"),
        ("a", "actions", "Actions"),
        # the footer shows only what the tab offers: these, in the Areas and Rubrics tabs
        Binding("k", "score_areas", "Score"),
        Binding("b", "label_area", "Label"),
        Binding("y", "confirm_area", "Confirm best"),
        Binding("h", "hide_areas", "Areas shown"),
        Binding("ctrl+s", "save_rubric", "Save", priority=True),
        Binding("ctrl+r", "revert_rubric", "Revert", priority=True),
        Binding("z", "export_sheet", "Spreadsheet CSV"),
        Binding("escape", "leave_editor", "Leave the editor", show=False),
        ("t", "switch_tab", "Tab"),
        ("s", "sync", "Sync"),
        ("l", "legend", "Legend"),
        ("g", "toggle_green", "🟢 on/off"),
        ("x", "ignore", "Ignore"),
        ("q", "quit", "Quit"),
        Binding("n", "toggle_unsent", "Unsent only", show=False),
        Binding("d", "details", "Details", show=False),
        Binding("o", "open", "Browser", show=False),
        Binding("v", "view_pdf", "Open PDF", show=False),
        Binding("w", "folder", "Paper folder", show=False),
        Binding("p", "download('field_pdf')", "PDF", show=False),
        Binding("u", "download('field_supplementary')", "Supplementary", show=False),
        Binding("i", "inspect", "Inspect", show=False),
        Binding("m", "mail", "Templated email", show=False),
        Binding("c", "comment", "Comment", show=False),
        Binding("e", "email", "Email", show=False),
        Binding("r", "reload", "Reload", show=False),
        *(Binding(k, f"prefer('{c}')", c, show=False) for k, c in PREFERENCE_KEYS.items()),
    ]

    def __init__(
        self, config: dict, embeddings: dict | None = None, cache_only: bool = False
    ) -> None:
        super().__init__()
        self.config = config
        self.embeddings_given = embeddings or {}  # --embeddings-* options
        self.cache_only = cache_only  # --cache-only: never ask the embedding endpoint
        self.area_include = tuple(config["areas_include"])
        self.area_results: dict[int, dict] | None = None  # None: not loaded yet
        self.area_codes: list[str] = []
        self.area_rows: list[dict] = []
        self.area_about = ""  # model, included data, rubrics' version
        self.area_view = core.areas_view()
        self.labels = core.labels()  # the area the AC gave each paper
        self.preferences = core.preferences()  # the outcome the AC prefers for each paper
        self.ac_notes = core.notes()  # why the AC prefers each paper's outcome
        self.accept_marked: set[int] = set()  # Acceptance tab: papers to set a preference for
        self.pangram: dict[
            int, dict[str, tuple[str, str, float | None]]
        ] = {}  # the PCs' Pangram verdicts
        self.agents: dict[int, int] = {}  # "agent" occurrences per downloaded paper
        self.rubrics: dict[str, dict] = {}  # as saved
        self.rubric_drafts: dict[str, str] = {}  # unsaved edits, by code
        self.rubric_code: str | None = None  # the one in the editor
        # Reviews tab: each review against the review rubric
        self.review_rubric: dict = {}  # as saved
        self.review_results: list[dict] | None = None  # None: not loaded yet
        self.review_rows: list[dict] = []  # as shown: the poor ones first
        self.review_marked: set[tuple[int, str]] = set()  # (number, Reviewer_xxxx)
        self.review_about = ""  # model, rubric version
        # each review's link and fields, by (number, Reviewer_xxxx): to read it, or open it
        self.review_notes: dict[tuple[int, str], tuple[str, list[tuple[str, str]]]] = {}
        self.review_records: dict[int, dict] = {}  # the records the review scores come from
        self.issues: list[Issue] = []  # plus one GREEN row per paper without issues
        self.ignored: set[tuple[int, str]] = set()  # (number, code) the user ignores
        self.hide_green = False
        self.unsent_only = False  # only issues no sent comment or email listed
        # papers whose current PDF went through the document checks
        self.inspected: set[int] = set()
        self.latest: dict | None = None  # the latest snapshot
        self.papers: list[dict] = []  # the latest snapshot's
        self.sent: list[dict] = []  # the history, newest first
        self.marked: set[tuple[int, str]] = set()  # issues: (number, code)
        # SPCs tab: a tree of SPC -> paper -> issue rows; marks are per SPC, as are emails
        self.spc_marked: set[tuple[str, int, str]] = set()  # (spc, number, code)
        self.spc_closed: set[tuple[str, int | None]] = set()  # collapsed (spc, None), (spc, #)
        self.spc_rows: list[tuple[str, int | None, Issue | None, set]] = []  # ..., issue keys

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="summary")
        with TabbedContent(id="tabs"):
            with TabPane("Papers", id="papers"):
                with Horizontal():
                    with Vertical(id="queue"):
                        yield Input(
                            placeholder="Filter by SPC, paper # or issue (f to focus, Enter to apply)",
                            id="filter",
                        )
                        yield DataTable(id="issues", cursor_type="row", zebra_stripes=True)
                    yield VerticalScroll(Static(id="paper-detail"), id="paper-panel")
            with TabPane("SPCs", id="spcs-tab"):
                with Horizontal():
                    yield DataTable(id="spcs", cursor_type="row", zebra_stripes=True)
                    yield VerticalScroll(Static(id="spc-issues"), id="spc-panel")
            with TabPane("History", id="history-tab"):
                with Horizontal():
                    yield DataTable(id="history", cursor_type="row", zebra_stripes=True)
                    yield VerticalScroll(Static(id="history-entry"), id="history-panel")
            with TabPane("Areas", id="areas-tab"):
                with Horizontal():
                    # # and Title stay in view while scrolling right through the areas
                    yield DataTable(
                        id="areas", cursor_type="row", zebra_stripes=True, fixed_columns=2
                    )
                    yield VerticalScroll(Static(id="area-detail"), id="area-panel")
            with TabPane("Reviews", id="scores-tab"):
                with Horizontal():
                    yield DataTable(id="scores", cursor_type="row", zebra_stripes=True)
                    yield VerticalScroll(Static(id="score-detail"), id="score-panel")
            with TabPane("Rubrics", id="rubrics-tab"):
                with Horizontal():
                    yield DataTable(id="rubrics", cursor_type="row", zebra_stripes=True)
                    with Vertical(id="rubric-pane"):
                        yield Static(id="rubric-note")  # above: never pushed out of view
                        yield TextArea(id="rubric-editor", soft_wrap=True)
            with TabPane("Acceptance", id="acceptance-tab"):
                with Horizontal():
                    with Vertical(id="accept-left"):
                        with Horizontal(id="accept-cuts"):
                            for key, label in (("main", "Main track"), ("findings", "Findings")):
                                yield Static(f"{label} from", classes="accept-label")
                                yield Input(
                                    str(self.config[f"acceptance_{key}_min"]),
                                    type="number",
                                    id=f"accept-{key}",
                                )
                            yield Static("Your area", classes="accept-label")
                            yield Select([], prompt="none", id="accept-area")
                        with Horizontal(id="accept-prefs"):
                            yield Static("Yours:", classes="accept-label")
                            for key, choice in PREFERENCE_KEYS.items():
                                name = f"{key} {choice.replace('_', ' ')}"
                                yield Button(name, id=f"prefer-{choice}", compact=True)
                            yield Button("note… (enter)", id="note", compact=True)
                        yield DataTable(id="acceptance", cursor_type="row", zebra_stripes=True)
                    with VerticalScroll(id="accept-panel"):
                        yield Static(id="accept-note")
                        yield Static(id="accept-summary")
        yield Footer(compact=True)

    DEFAULT_CSS = (
        "#queue { width: 3fr; } #paper-panel { width: 2fr; padding: 0 1; }"
        " #spcs { width: 3fr; } #spc-panel { width: 2fr; padding: 0 1; }"
        " #history { width: 3fr; } #history-panel { width: 2fr; padding: 0 1; }"
        " #areas { width: 2fr; } #area-panel { width: 1fr; padding: 0 1; }"
        " #rubrics { width: 1fr; } #rubric-pane { width: 2fr; }"
        " #scores { width: 3fr; } #score-panel { width: 2fr; padding: 0 1; }"
        # the tabs take the height left, so a tall pane scrolls inside rather than the screen
        " #tabs { height: 1fr; } #tabs ContentSwitcher, #tabs TabPane { height: 1fr; }"
        " #rubrics-tab Horizontal { height: 1fr; }"
        " #accept-left { width: 3fr; } #accept-panel { width: 2fr; padding: 0 1; }"
        " #accept-cuts { height: auto; } #accept-cuts Input { width: 12; }"
        " #accept-cuts Select { width: 18; }"
        # the table takes the height left, so its horizontal scrollbar stays in view
        " #acceptance { height: 1fr; } #accept-prefs { height: auto; overflow-x: auto; }"
        " #accept-note { margin-bottom: 1; }"
        " #accept-prefs Button { width: auto; min-width: 0; margin: 1 0 0 1; }"
        " .accept-label { width: auto; padding: 1 1 0 2; }"
        " #rubric-editor { height: 1fr; } #rubric-note { height: auto; max-height: 10; padding: 0 1; }"
    )
    PANEL_WIDTH_MIN = 120  # narrower terminals keep the whole width for the queue

    def on_mount(self) -> None:
        issues = self.query_one("#issues", DataTable)
        self.mark_column = issues.add_column("", width=1)  # empty until something is marked
        issues.add_columns("Status", "Paper", "Commented", "Emailed", "SPC", "Issue")
        self.query_one("#history", DataTable).add_columns("", "When", "Kind", "Via", "To")
        spcs = self.query_one("#spcs", DataTable)
        self.spc_mark_column = spcs.add_column("", width=1)
        spcs.add_columns(
            "SPC · paper · issue",
            "Status",
            "Check",
            "Papers",
            "Open",
            ICONS[RED],
            ICONS[YELLOW],
            "Emailed",
        )
        scores = self.query_one("#scores", DataTable)
        self.score_mark_column = scores.add_column("", width=1)
        scores.add_columns(
            "#", "Commented", "Review", "Score", "Alerts", "Words", "Rating", "Missing"
        )
        accepting = self.query_one("#acceptance", DataTable)
        self.accept_mark_column = accepting.add_column("", width=1)
        accepting.add_columns(
            "#", "Score", "Ratings (confidence)", "Findings", "Reviewers", "Meta-review",
            "Yours", "Best area", "Agent", "Pangram paper", "Pangram abstract", "Note",
        )  # fmt: skip
        self.query_one("#rubrics", DataTable).add_columns(
            "Code", "Copy", "Topics", "Exemplars", "Rules", "Area"
        )
        self.fill_rubrics()
        self.action_reload()
        issues.focus()

    @mounted
    def on_resize(self, event: events.Resize) -> None:
        self.query_one("#paper-panel").display = event.size.width >= self.PANEL_WIDTH_MIN
        self.show_paper()

    def action_reload(self) -> None:
        state = core.current(self.config)
        self.pangram = core.pangram()
        # ponytail: pdftotext on each PDF not yet extracted, at every reload; a worker if slow
        self.agents = {
            r["number"]: n
            for r in core.records()
            if (n := papers.agent_count(r, self.config, core.DIR_PAPERS)) is not None
        }
        self.latest, self.inspected, self.ignored = state.latest, state.inspected, state.ignored
        self.papers = state.latest["papers"] if state.latest else []
        if state.latest is None:
            self.issues = []
            text = f"No snapshots in {core.DIR_SNAPSHOTS}: press s to sync"
        else:
            self.issues = state.issues + green_rows(state.latest, state.issues)
            lines = summary(
                state.latest, self.config, state.previous, state.documents, state.ignored
            )
            text = "\n".join(lines)
            for severity, icon in ICONS.items():
                text = text.replace(f" {severity}", f" {icon}")
        fresh = core.freshness(self.latest, self.config)
        header = Text(f"{phase(self.config, date.today())}  ·  ", "bold")
        header.append(fresh, "bold yellow" if fresh.startswith("⚠") else "")
        self.query_one("#summary", Static).update(Text.assemble(header, "\n", text))
        self.fill_history()  # first: the table shows when each issue went out
        self.fill()
        self.fill_spcs()
        self.fill_areas()  # the snapshot's review figures
        self.fill_acceptance()

    def last_sent(self, issue: Issue, kind: str) -> str:
        """When a sent `kind` ("comment", "email") last listed the issue (MM-DD), or ""."""
        if issue.severity == GREEN:
            return ""
        return next(
            (
                e["at"][5:10]
                for e in self.sent  # newest first
                if e["kind"] == kind
                and e["status"] == "sent"
                and papers.mentions(e, issue.number, issue.code, issue.message)
            ),
            "",
        )

    def fill(self) -> None:
        table = self.query_one("#issues", DataTable)
        table.clear()
        needle = self.query_one("#filter", Input).value.lower()
        for n, i in enumerate(self.issues):
            if not matches(i, needle) or (self.hide_green and i.severity == GREEN):
                continue
            sent = self.last_sent(i, "comment"), self.last_sent(i, "email")
            done = any(sent) or i.severity == GREEN or (i.number, i.code) in self.ignored
            if self.unsent_only and done:
                continue
            spcs = ", ".join(i.spcs) or "(no SPC)"
            mark = MARK if (i.number, i.code) in self.marked else ""
            if (i.number, i.code) in self.ignored:  # still listed, in gray
                number, *gray = [Text(str(c), GRAY) for c in (i.number, spcs, i.message)]
                table.add_row(mark, IGNORED, number, *sent, *gray, key=str(n))
            else:
                table.add_row(mark, ICONS[i.severity], i.number, *sent, spcs, i.message, key=str(n))
        self.show_paper()

    def active(self) -> list[Issue]:
        """The issues not ignored: what emails and comments are about."""
        return [i for i in self.issues if (i.number, i.code) not in self.ignored]

    def action_ignore(self) -> None:
        """Ignores the marked issues (else the selected one), or counts them again if they all
        are ignored."""
        issue = self.selected()
        if self.query_one(TabbedContent).active != "papers" or issue is None:
            return
        found = [i for i in self.issues if (i.number, i.code) in self.marked] or [issue]
        found = [i for i in found if i.severity != GREEN]
        if not found:
            self.notify("Nothing to ignore: every check passes")
            return
        keys, table = {(i.number, i.code) for i in found}, self.query_one("#issues", DataTable)
        undo, row = keys <= self.ignored, table.cursor_row
        core.ignore(keys, undo)
        self.action_reload()
        table.move_cursor(row=row)
        what = "counted again" if undo else "ignored: gray, left out of emails and comments"
        about = (
            f"#{found[0].number} {found[0].message}" if len(found) == 1 else f"{len(found)} issues"
        )
        self.notify(f"{about}: {what}")

    def by_spc(self) -> dict[str, list[Issue]]:
        """Open issues per SPC, every SPC of the snapshot included."""
        found: dict[str, list[Issue]] = {
            spc: [] for p in self.papers for spc in p["spcs"] or ["(no SPC)"]
        }
        for i in self.active():
            if i.severity != GREEN:
                for spc in i.spcs or ("(no SPC)",):
                    found.setdefault(spc, []).append(i)
        return found

    def fill_history(self) -> None:
        self.sent = papers.history(core.FILE_HISTORY)
        table = self.query_one("#history", DataTable)
        table.clear()
        for n, e in enumerate(self.sent):
            ok = ICONS[GREEN] if e["status"] == "sent" else ICONS[RED]
            when = e["at"][:16].replace("T", " ")
            table.add_row(ok, when, e["kind"], e["via"], e["to"], key=str(n))
        self.show_history()
        if self.review_results:  # the Reviews tab shows what reached each reviewer
            self.fill_reviews()

    @on(DataTable.RowHighlighted, "#history")
    @mounted
    def show_history(self) -> None:
        table, text = self.query_one("#history", DataTable), Text()
        if table.row_count:
            e = self.sent[
                int(table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value or 0)
            ]
            text.append(f"{e['kind'].title()} {e['status']}, {e['at']}\n", "bold")
            text.append(f"To: {e['to']} ({', '.join(e['recipients'])})\n")
            text.append(f"Via #{e['via']}, about {', '.join(f'#{n}' for n in e['papers'])}\n")
            if e["template"]:
                text.append(f"Template: {e['template']}\n")
            text.append(f"\n{e['subject']}\n\n", "bold cyan")
            text.append(e["body"])
        else:
            text.append("Nothing sent from this app yet", "italic")
        self.query_one("#history-entry", Static).update(text)

    def spc_mark(self, keys: set) -> str:
        return MARK if keys and keys <= self.spc_marked else "–" if keys & self.spc_marked else ""

    def fill_spcs(self) -> None:
        """SPCs, worst first, expanded into their papers and issues; Enter collapses a row."""
        table = self.query_one("#spcs", DataTable)
        row = table.cursor_row
        table.clear()
        self.spc_rows = []
        by_spc = self.by_spc()
        count = {
            spc: sum(spc in (p["spcs"] or ["(no SPC)"]) for p in self.papers) for spc in by_spc
        }

        def add(spc: str, number: int | None, issue: Issue | None, mine: list[Issue]) -> None:
            keys = {(spc, i.number, i.code) for i in mine}
            reds = sum(i.severity == RED for i in mine)
            status = ICONS[RED if reds else YELLOW if mine else GREEN]
            if issue:
                cells = [Text(f"    {issue.message}"), status, issue.code.split(":")[0], "", ""]
                cells += ["", "", self.last_sent(issue, "email")]
            else:
                arrow = "▸" if (spc, number) in self.spc_closed else "▾" if mine else " "
                label = f"{arrow} {spc}" if number is None else f"  {arrow} #{number}"
                papers = (count[spc], len({i.number for i in mine})) if number is None else ("", "")
                emailed = next(
                    (e["at"][5:10] for e in self.sent if e["to"] == spc and e["status"] == "sent"),
                    "",
                )
                cells = [label, status, "", *papers, reds, len(mine) - reds]
                cells.append(emailed if number is None else "")
            table.add_row(self.spc_mark(keys), *cells, key=str(len(self.spc_rows)))
            self.spc_rows.append((spc, number, issue, keys))

        for spc, mine in sorted(
            by_spc.items(),
            key=lambda kv: (-sum(i.severity == RED for i in kv[1]), -len(kv[1]), kv[0]),
        ):
            add(spc, None, None, mine)
            if (spc, None) in self.spc_closed:
                continue
            for number in sorted({i.number for i in mine}):
                theirs = [i for i in mine if i.number == number]
                add(spc, number, None, theirs)
                if (spc, number) not in self.spc_closed:
                    for i in theirs:
                        add(spc, number, i, [i])
        table.move_cursor(row=row)
        self.show_spc()

    def spc_row(self) -> tuple[str, int | None, Issue | None, set] | None:
        table = self.query_one("#spcs", DataTable)
        if not table.row_count:
            return None
        key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        return self.spc_rows[int(key.value or 0)]

    def selected_spc(self) -> str | None:
        row = self.spc_row()
        return row[0] if row else None

    @on(DataTable.RowSelected, "#spcs")
    def spc_selected(self) -> None:
        """Expands or collapses an SPC or paper row; on an issue, shows its paper."""
        if not (row := self.spc_row()):
            return
        spc, number, issue, _ = row
        if issue:
            self.show_details(issue.number)
            return
        self.spc_closed ^= {(spc, number)}
        self.fill_spcs()

    def spc_chosen(self) -> dict[str, list[Issue]]:
        """The marked issues per SPC, else those of the selected row."""
        by_spc = self.by_spc()
        if self.spc_marked:
            found = {s: [i for i in mine if (s, i.number, i.code) in self.spc_marked]
                     for s, mine in by_spc.items()}  # fmt: skip
            return {s: mine for s, mine in found.items() if mine}
        if not (row := self.spc_row()):
            return {}
        spc, _, _, keys = row
        return {spc: [i for i in by_spc[spc] if (spc, i.number, i.code) in keys]}

    @on(DataTable.RowHighlighted, "#spcs")
    @mounted
    def show_spc(self) -> None:
        spc, text = self.selected_spc(), Text()
        mine = self.by_spc().get(spc or "", [])
        if spc:
            text.append(f"{spc}\n", "bold")
            numbers = [p["number"] for p in self.papers if spc in (p["spcs"] or ["(no SPC)"])]
            text.append(f"{len(numbers)} papers: {', '.join(f'#{n}' for n in sorted(numbers))}\n\n")
        for number in sorted({i.number for i in mine}):
            text.append(f"#{number}\n", "bold cyan")
            for i in (i for i in mine if i.number == number):
                text.append(f"  {ICONS[i.severity]} {i.message}\n")
        if spc and not mine:
            text.append(f"{ICONS[GREEN]} nothing to do\n")
        theirs = [e for e in self.sent if e["to"] == spc]
        if spc and theirs:
            text.append("\nSent to them from this app\n", "bold underline")
            sent_lines(text, theirs)
        self.query_one("#spc-issues", Static).update(text)

    def action_switch_tab(self) -> None:
        tabs = self.query_one(TabbedContent)
        order = {
            "papers": ("spcs-tab", "#spcs"),
            "spcs-tab": ("history-tab", "#history"),
            "history-tab": ("areas-tab", "#areas"),
            "areas-tab": ("scores-tab", "#scores"),
            "scores-tab": ("rubrics-tab", "#rubrics"),
            "rubrics-tab": ("acceptance-tab", "#acceptance"),
        }
        tabs.active, table = order.get(tabs.active, ("papers", "#issues"))
        self.query_one(table, DataTable).focus()

    def sent_notice(self, failures: list[str], total: int, verb: str = "Sent") -> None:
        """After sending: the outcome, and the history tab updated."""
        self.fill_history()
        self.fill()
        self.fill_spcs()
        summary = f"{verb} {total - len(failures)} of {total}"
        self.notify(
            "\n".join([*failures, summary]), severity="error" if failures else "information"
        )

    def review_then(
        self,
        review: "tuple[list[str], list[outreach.Item]]",
        field: str,
        limits: tuple[int, int] | None,
        verb: str,
        go: "Callable[[list[outreach.Item]], None]",
    ) -> None:
        """Shows everything about to go out, editable; calls `go` with the edited items only
        after a typed SEND."""

        def reviewed(items: "list[outreach.Item] | None") -> None:
            if items is None:
                self.notify(f"Nothing {verb.lower()}")
            else:
                go(items)

        self.push_screen(Review(*review, field, limits), reviewed)

    def notes(self) -> list[str]:
        return [core.freshness(self.latest, self.config)]

    def send(self, drafts: list[papers.Draft], unreachable: list[str], what: str = "") -> None:
        def go(items: "list[outreach.Item]") -> None:
            edited = [d._replace(subject=i.title, body=i.text) for d, i in zip(drafts, items)]
            self.online(
                f"Sending {len(edited)} messages{what}…",
                lambda client, progress: papers.deliver(
                    client, edited, progress, core.FILE_HISTORY
                ),
                lambda failures: self.sent_notice(failures, len(edited)),
            )

        review = outreach.review(drafts, unreachable, self.sent, self.notes())
        self.review_then(review, "Subject", None, "Sent", go)

    def action_comment(self) -> None:
        if self.query_one(TabbedContent).active == "scores-tab":
            self.comment_reviews()
            return
        if not (numbers := self.scope()):
            return
        records = core.records()
        # one paper: its reviewers can be picked one by one, as on OpenReview
        one = [r for r in records if [r["number"]] == list(numbers)]
        anonymous = one[0]["names"].get("reviewers_anon", "Reviewer_") if one else None
        reviewers = sorted(g for g in one[0]["groups"] if g.startswith(anonymous)) if one else []
        compose = self.commenter(self.chosen(), records, numbers)
        self.push_screen(CommentForm(numbered(numbers), reviewers), compose)

    def commenter(
        self,
        issues: "list[Issue] | Callable[[list[str]], list[Issue]]",
        records: list[dict],
        numbers: list[int],
    ) -> "Callable[[tuple[outreach.CommentTemplate | None, list[str]] | None], None]":
        """What composes, reviews and posts the comments once CommentForm says how; `issues`
        may depend on the readers chosen."""

        def compose(chosen: "tuple[outreach.CommentTemplate | None, list[str]] | None") -> None:
            if chosen is None:
                return
            template, readers = chosen
            latest = self.latest
            today = date.fromisoformat(latest["taken_at"][:10]) if latest else date.today()
            about = issues(readers) if callable(issues) else issues
            found, skipped = outreach.comments(
                about, records, set(numbers), readers, self.config, today, template
            )
            if not found:
                self.notify("\n".join([*skipped, "Nothing to comment on"]))
                return

            def go(items: "list[outreach.Item]") -> None:
                edited = [c._replace(title=i.title, text=i.text) for c, i in zip(found, items)]
                self.online(
                    f"Posting {len(edited)} comments…",
                    lambda client, progress: papers.post_comments(
                        client, edited, progress, core.FILE_HISTORY
                    ),
                    lambda failures: self.sent_notice(failures, len(edited), "Posted"),
                )

            review = outreach.review_comments(found, skipped, self.sent, self.notes())
            self.review_then(review, "Title", outreach.COMMENT_LIMITS, "Posted", go)

        return compose

    def action_mail(self) -> None:
        by_spc: dict[str, list[Issue]] = {}
        numbers: set[int] | None = None
        if self.on_spcs():
            if not (by_spc := self.spc_chosen()):
                return
            scope = next(iter(by_spc)) if len(by_spc) == 1 else f"{len(by_spc)} SPCs"
        else:
            if not (shown := self.scope()):
                return
            numbers, scope = set(shown), numbered(shown)

        def chosen(template: outreach.Template | None) -> None:
            if template is None:
                return
            latest = self.latest
            today = date.fromisoformat(latest["taken_at"][:10]) if latest else date.today()
            records = core.records()
            if by_spc and template.audience == "spcs":  # each SPC, only the issues marked for them
                parts = [
                    outreach.compose(template, mine, records, self.config, today, {spc})
                    for spc, mine in by_spc.items()
                ]
            elif by_spc:  # to the papers' reviewers: once per paper, whichever SPC it was under
                issues = list(dict.fromkeys(i for mine in by_spc.values() for i in mine))
                parts = [outreach.compose(template, issues, records, self.config, today)]
            else:
                parts = [
                    outreach.compose(
                        template, self.chosen(), records, self.config, today, None, numbers
                    )
                ]
            drafts = [d for found, _ in parts for d in found]
            unreachable = [u for _, missing in parts for u in missing]
            if not drafts:
                self.notify("\n".join([*unreachable, f"Nothing to send with {template.name}"]))
                return

            self.send(drafts, unreachable, f" ({template.name})")

        if by_spc:
            about = list(dict.fromkeys(i for mine in by_spc.values() for i in mine))
        else:
            about = [i for i in self.chosen() if numbers and i.number in numbers]
        self.push_screen(Templates(scope, about), chosen)

    def action_legend(self) -> None:
        self.push_screen(Legend(self.config))

    def action_toggle_green(self) -> None:
        self.hide_green = not self.hide_green
        self.fill()

    def action_toggle_unsent(self) -> None:
        self.unsent_only = not self.unsent_only
        self.fill()
        self.notify(
            "Only issues never commented on or emailed" if self.unsent_only else "All issues"
        )

    @on(Input.Changed, "#filter")
    def filter_changed(self) -> None:
        self.fill()

    @on(Input.Changed, "#accept-main, #accept-findings")
    def cuts_changed(self) -> None:
        self.fill_acceptance()

    def cuts(self) -> tuple[float, float] | None:
        """The cut-offs typed in the Acceptance tab, or None while one is not a number."""
        try:
            return tuple(  # type: ignore[return-value]
                float(self.query_one(f"#accept-{key}", Input).value) for key in ("main", "findings")
            )
        except ValueError:
            return None

    @on(Select.Changed, "#accept-area")
    def area_changed(self, event: Select.Changed) -> None:
        mine = event.value if isinstance(event.value, str) else ""
        if mine != self.area_view["mine"]:
            self.area_view["mine"] = mine
            core.save_areas_view(self.area_view)
        self.fill_acceptance()

    def off_area(self) -> tuple[str, dict[int, str], int]:
        """The AC's area ("": none), why each active paper outside it belongs elsewhere, and
        how many papers have neither area scores nor a label."""
        area = self.query_one("#accept-area", Select).value
        mine = area if isinstance(area, str) else ""
        found, unscored = {}, 0
        for p in acceptance.active(self.latest or {"papers": []}) if mine else []:
            result = (self.area_results or {}).get(p["number"])
            unscored += not (result or self.labels.get(p["number"]))
            if why := acceptance.misfit(mine, result, self.labels.get(p["number"])):
                found[p["number"]] = why
        return mine, found, unscored

    def fill_acceptance(self) -> None:
        """Both scenarios at the typed cut-offs: per paper (with its best area, red when not
        the AC's), then the rates, also with the papers outside the AC's area rejected, the
        papers where they differ, and how many papers each cut-off would take."""
        table, panel = self.query_one("#acceptance", DataTable), Text()
        kept = self.accept_row()  # the cursor stays on its paper
        table.clear()
        cuts = self.cuts()
        if self.latest is None or cuts is None:
            panel.append("Type two numbers as cut-offs" if self.latest else "No snapshot yet")
            self.query_one("#accept-summary", Static).update(panel)
            return
        papers = sorted(
            acceptance.active(self.latest),
            key=lambda p: -(acceptance.score(p) or -math.inf),
        )
        names = {
            acceptance.MAIN: Text("main", "bold green"),
            acceptance.FINDINGS: Text("findings", "cyan"),
            acceptance.REJECT: Text("reject", GRAY),
            acceptance.NONE: Text("—", GRAY),
        }
        mine, off_area, _ = self.off_area()

        def yours(number: int) -> Text:
            choice = self.preferences.get(number)
            name = names[acceptance.preferred(choice)]
            return Text(choice.replace("_", " "), name.style) if choice else name

        colors = {"AI": "bold red", "Mixed": "yellow"}

        def detected(number: int, kind: str) -> Text:
            found = self.pangram.get(number, {}).get(kind)
            if not found:
                return Text("—", GRAY)
            prediction, confidence, share = found
            # padded: sorting the column as text orders it by the AI share
            shown = ("" if share is None else f"{share:3.0f}% ") + f"{prediction} ({confidence})"
            return Text(shown, colors.get(prediction, ""))

        top = max((self.agents.get(p["number"], 0) for p in papers), default=0) or 1

        def agent(number: int) -> Text:
            if number not in self.agents:
                return Text("—", GRAY)
            count = self.agents[number]
            # padded: sorting the column as text orders it by the count
            return Text(f"{count:5d} ({100 * count / top:3.0f} %)")

        outcomes = []
        for p in papers:
            label, result = self.labels.get(p["number"]), (self.area_results or {}).get(p["number"])
            best = label or (areas.ranking(result)[0] if result else "—")
            ours, meta = acceptance.by_reviewers(p, *cuts), acceptance.by_meta(p)
            outcomes.append(
                (p["number"], ours, meta, acceptance.preferred(self.preferences.get(p["number"])))
            )
            value = acceptance.score(p)
            ratings = ", ".join(
                f"{r['rating']} ({r.get('confidence') or '?'})"
                for r in p["reviews"]
                if r["rating"] is not None
            )
            table.add_row(
                MARK if p["number"] in self.accept_marked else "",
                p["number"],
                "—" if value is None else f"{value:.2f}",
                ratings,
                "no" if p.get("findings_opt_in") == "No" else "yes",
                names[ours],
                names[meta],
                yours(p["number"]),
                Text(best, "bold red") if p["number"] in off_area else best,
                agent(p["number"]),
                detected(p["number"], "full_paper"),
                detected(p["number"], "abstract"),
                textwrap.shorten(self.ac_notes.get(p["number"], ""), 40, placeholder="…"),
                key=str(p["number"]),
            )
        if kept is not None and str(kept) in table.rows:
            table.move_cursor(row=table.get_row_index(str(kept)))
        self.show_accept_note()
        total = len(papers)
        panel.append(f"{total} active papers (withdrawn and desk rejected left out)\n", "bold")
        panel.append(f"Main track from {cuts[0]:g}, Findings from {cuts[1]:g}\n")
        known = sum(p["number"] in self.pangram for p in papers)
        panel.append(
            f"Pangram: {known} of them, from the CSVs in {core.DIR_PANGRAM}\n\n"
            if self.pangram
            else f"Pangram: none, put the PCs' CSV export in {core.DIR_PANGRAM}\n\n",
            "dim",
        )
        scenarios = [
            ("Reviewers' ratings, weighted by confidence", 1, "no ratings"),
            ("Meta-reviews' recommendations", 2, "no meta-review"),
        ]
        if mine:
            scenarios += [(f"{t}, outside {mine} rejected", c, m) for t, c, m in scenarios]
        scenarios.append(("Your preferences", 3, "no preference"))
        for title, column, missing in scenarios:
            outside = title.endswith(" rejected")
            counted = acceptance.counts(
                [acceptance.REJECT if outside and o[0] in off_area else o[column] for o in outcomes]
            )
            panel.append(f"{title}\n", "bold underline")
            for outcome, label in (
                (acceptance.MAIN, "Main track"),
                (acceptance.FINDINGS, "Findings"),
                (acceptance.REJECT, "Rejected"),
                (acceptance.NONE, missing),
            ):
                share = f"{100 * counted[outcome] / total:5.1f}%" if total else "  —"
                panel.append(f"  {label:<15}{counted[outcome]:>4}  {share}\n")
            if column == 3:
                weak = [n for n in self.preferences.values() if n.startswith("weak_")]
                panel.append(f"  of which weak  {len(weak):>4}\n")
            panel.append("\n")
        differ = [
            f"#{n} ({ours} / {meta})"
            for n, ours, meta, _ in outcomes
            if acceptance.NONE not in (ours, meta) and ours != meta
        ]
        panel.append(f"Where they differ (reviewers / meta-review): {len(differ)}\n", "bold")
        panel.append(("  " + ", ".join(differ) if differ else "  none") + "\n\n")
        panel.append("Papers scoring at least each cut-off\n", "bold underline")
        for cut, count in acceptance.sweep(papers):
            panel.append(f"  ≥ {cut:4.1f}  {count:>4}  {100 * count / total:5.1f}%\n")
        self.query_one("#accept-summary", Static).update(panel)

    def action_export_sheet(self) -> None:
        if self.latest is None or self.cuts() is None:
            self.notify("Needs a snapshot and two numbers as cut-offs", severity="error")
            return
        formats = [
            ("The PCs' AC spreadsheet (columns E-K)", "", "sheet"),
            ("Columns you pick, as the table shows them", "", "custom"),
        ]

        def picked(choice: str | None) -> None:
            if choice == "sheet":
                self.export_sheet()
            elif choice == "custom":
                table = self.query_one("#acceptance", DataTable)
                labels = [str(c.label) for c in table.columns.values() if str(c.label)]
                options = [(c, c, True) for c in labels] + [(c, c, False) for c in papers.EXTRAS]

                def chosen(columns: set[str] | None) -> None:
                    if columns:
                        self.export_custom(labels, columns)

                self.push_screen(Marks(options, "Columns to export", "Export", None), chosen)

        self.push_screen(Actions("Export the Acceptance tab as CSV", formats), picked)

    def export_name(self) -> str:
        cuts, (mine, _, _) = self.cuts() or (0, 0), self.off_area()
        return f"{cuts[0]:g}-{cuts[1]:g}" + (f"-{mine}" if mine else "")

    def export_custom(self, labels: list[str], chosen: set[str]) -> None:
        """The table's rows, in its order, with the chosen columns of the table, then of
        papers.EXTRAS from the cached records (empty for papers not cached)."""
        columns = [c for c in (*labels, *papers.EXTRAS) if c in chosen]
        table = self.query_one("#acceptance", DataTable)
        labels = [str(c.label) for c in table.columns.values()]  # with the mark column
        file = core.DIR_DATA / f"table-{self.export_name()}.csv"
        core.DIR_DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
        uncached = no_pdf = 0
        with file.open("w", newline="", encoding="utf-8") as out:
            writer = csv.writer(out)
            writer.writerow(columns)
            for row in table.ordered_rows:
                cells = dict(zip(labels, map(str, table.get_row(row.key))))
                cells["Note"] = self.ac_notes.get(int(row.key.value or 0), "")  # not shortened
                record = None
                if chosen & set(papers.EXTRAS):
                    try:
                        (record,) = core.records(int(row.key.value or 0))
                    except FileNotFoundError:
                        uncached += 1
                values = [
                    cells[c]
                    if c in cells
                    else papers.extra(record, c, self.config, core.DIR_PAPERS)
                    if record
                    else ""
                    for c in columns
                ]
                no_pdf += (
                    bool(record)
                    and "Paper text" in chosen
                    and not values[columns.index("Paper text")]
                )
                writer.writerow(values)
        missing = [f"{uncached} papers not cached (sync)"] * bool(uncached)
        missing += [f"{no_pdf} PDFs not downloaded (Papers tab: p)"] * bool(no_pdf)
        self.notify(f"Saved {file}" + (": " + ", ".join(missing) if missing else ""))

    def export_sheet(self) -> None:
        cuts = self.cuts()
        assert self.latest is not None and cuts is not None
        issues = [i for i in self.issues if (i.number, i.code) not in self.ignored]
        mine, off_area, unscored = self.off_area()
        file = core.DIR_DATA / f"sheet-{self.export_name()}.csv"
        core.DIR_DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
        with file.open("w", newline="", encoding="utf-8") as out:
            acceptance.write_sheet(
                self.latest, issues, cuts, out, off_area, self.preferences, self.ac_notes
            )
        more = f"; {unscored} papers without area scores (Areas tab: k)" if unscored else ""
        self.notify(
            f"Saved {file}: {len(off_area)} papers outside {mine}{more}"
            if mine
            else f"Saved {file}"
        )

    @on(Input.Submitted, "#filter")
    def filter_submitted(self) -> None:
        self.query_one("#issues", DataTable).focus()

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected) -> None:
        if event.data_table.id == "areas":
            self.sort_areas(str(event.column_key.value))
            return
        if event.data_table.id == "spcs":  # a tree: sorting would scatter it
            return
        event.data_table.sort(
            event.column_key,
            key=lambda v: (
                v
                if isinstance(v, int)
                else int(str(v))  # a gray paper number
                if str(v).isdigit()
                else RANKS.get(str(v), str(v))
            ),
        )

    @on(DataTable.RowSelected, "#issues")
    def issue_selected(self) -> None:
        self.action_details()

    def selected(self) -> Issue | None:
        table = self.query_one("#issues", DataTable)
        if not table.row_count:
            return None
        row = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        return self.issues[int(row.value or 0)]

    def action_open(self) -> None:
        tab = self.query_one(TabbedContent).active
        if tab == "scores-tab":
            if review := self.review_row():
                webbrowser.open(self.review_notes[(review["number"], review["name"])][0])
            return
        number = None  # the paper on the selected row, in any tab whose rows are papers
        if tab == "papers" and (issue := self.selected()):
            number = issue.number
        elif tab == "spcs-tab" and (spc := self.spc_row()):
            number = spc[1]  # None on an SPC's own row
        elif tab == "areas-tab" and (row := self.area_row()):
            number = row["number"]
        elif tab == "acceptance-tab":
            number = self.accept_row()
        url = next((p["url"] for p in self.papers if p["number"] == number), None)
        if url:
            webbrowser.open(url)

    def action_details(self) -> None:
        if issue := self.selected():
            self.show_details(issue.number)

    def paper_text(self, number: int) -> Text:
        mine = [i for i in self.issues if i.number == number and i.severity != GREEN]
        try:
            (record,) = core.records(number)
        except FileNotFoundError:
            record = None
        inspected = number in self.inspected
        sent = [e for e in self.sent if papers.about(e, number)]
        return details(number, record, self.config, mine, inspected, sent, self.ignored)

    def show_details(self, number: int) -> None:
        self.push_screen(Paper(self.paper_text(number)))

    @on(DataTable.RowHighlighted, "#issues")
    @mounted
    def show_paper(self) -> None:
        """The selected paper's details, beside the queue when the terminal is wide enough."""
        panel = self.query_one("#paper-panel")
        if panel.display:
            issue = self.selected()
            text = self.paper_text(issue.number) if issue else Text("No paper", "italic")
            self.query_one("#paper-detail", Static).update(text)

    def shown(self) -> set[tuple[int, str]]:
        rows = self.query_one("#issues", DataTable).rows
        return {(i.number, i.code) for i in (self.issues[int(k.value or 0)] for k in rows)}

    def chosen(self) -> list[Issue]:
        """The issues emails and comments list: the marked ones, else all those not ignored."""
        found = self.active()
        return [i for i in found if (i.number, i.code) in self.marked] if self.marked else found

    def scope(self) -> list[int]:
        """The papers of the marked issues, else the selected one."""
        if self.marked:
            return sorted({number for number, _ in self.marked})
        issue = self.selected()
        return [issue.number] if issue else []

    def on_spcs(self) -> bool:
        return self.query_one(TabbedContent).active == "spcs-tab"

    def show_marks(self) -> None:
        """Updates the mark column in place, keeping the cursor where it is."""
        table = self.query_one("#issues", DataTable)
        for key in table.rows:
            i = self.issues[int(key.value or 0)]
            mark = MARK if (i.number, i.code) in self.marked else ""
            table.update_cell(key, self.mark_column, mark)
        spcs = self.query_one("#spcs", DataTable)
        for key in spcs.rows:
            mark = self.spc_mark(self.spc_rows[int(key.value or 0)][3])
            spcs.update_cell(key, self.spc_mark_column, mark)

    def accept_row(self) -> int | None:
        """The paper on the Acceptance tab's selected row."""
        table = self.query_one("#acceptance", DataTable)
        if not table.row_count:
            return None
        return int(table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value or 0)

    def accept_numbers(self) -> list[int]:
        """The marked papers of the Acceptance tab, else the selected one."""
        number = self.accept_row()
        return sorted(self.accept_marked) or ([] if number is None else [number])

    def show_accept_marks(self) -> None:
        table = self.query_one("#acceptance", DataTable)
        for key in table.rows:
            mark = MARK if int(key.value or 0) in self.accept_marked else ""
            table.update_cell(key, self.accept_mark_column, mark)

    @on(DataTable.RowHighlighted, "#acceptance")
    @mounted
    def show_accept_note(self) -> None:
        """The selected paper's preference and whole note, above the summary."""
        number = self.accept_row()
        text = Text()
        if number is not None:
            text.append(f"#{number}  ", "bold")
            choice = self.preferences.get(number)
            text.append(f"yours: {choice.replace('_', ' ') if choice else '—'}\n", "bold")
            text.append(
                self.ac_notes.get(number) or "No note", "" if number in self.ac_notes else GRAY
            )
            text.append(
                "\nenter or note… edits the note of the marked papers, else this one", "dim"
            )
        self.query_one("#accept-note", Static).update(text)

    @on(DataTable.RowSelected, "#acceptance")
    def accept_selected(self) -> None:
        if numbers := self.accept_numbers():
            self.edit_note(numbers)

    @on(Button.Pressed, "#accept-prefs Button")
    def pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "note":
            if numbers := self.accept_numbers():
                self.edit_note(numbers)
            return
        self.action_prefer((event.button.id or "").removeprefix("prefer-"))

    def action_prefer(self, choice: str) -> None:
        """Sets your preference ("none": removes it) for the marked papers, else the selected."""
        numbers = self.accept_numbers()
        if not numbers:
            return
        self.preferences = core.prefer(numbers, None if choice == "none" else choice)
        self.fill_acceptance()
        what = "no preference" if choice == "none" else choice.replace("_", " ")
        self.notify(f"{numbered(numbers).capitalize()}: {what}")

    def edit_note(self, numbers: list[int]) -> None:
        """Edits the note of the papers, starting from theirs when they all share one."""
        shared = {self.ac_notes.get(n, "") for n in numbers}

        def done(text: str | None) -> None:
            if text is not None:
                self.ac_notes = core.note(numbers, text)
                self.fill_acceptance()
                self.notify(f"{numbered(numbers).capitalize()}: note saved")

        start = shared.pop() if len(shared) == 1 else ""
        self.push_screen(NoteForm(numbered(numbers), start), done)

    def action_mark(self) -> None:
        if self.query_one(TabbedContent).active == "acceptance-tab":
            if (number := self.accept_row()) is not None:
                self.accept_marked ^= {number}
                self.show_accept_marks()
            return
        if self.query_one(TabbedContent).active == "scores-tab":
            if review := self.review_row():
                key = (review["number"], review["name"])
                self.review_marked ^= {key}
                table = self.query_one("#scores", DataTable)
                mark = MARK if key in self.review_marked else ""
                table.update_cell(f"{key[0]}:{key[1]}", self.score_mark_column, mark)
            return
        if self.on_spcs():
            if row := self.spc_row():
                keys = row[3]
                self.spc_marked = (
                    self.spc_marked - keys if keys <= self.spc_marked else self.spc_marked | keys
                )
        elif issue := self.selected():
            self.marked ^= {(issue.number, issue.code)}
        self.show_marks()

    def action_mark_all(self) -> None:
        if self.query_one(TabbedContent).active == "acceptance-tab":
            table = self.query_one("#acceptance", DataTable)
            shown = {int(key.value or 0) for key in table.rows}
            self.accept_marked = set() if shown <= self.accept_marked else shown
            self.show_accept_marks()
            count = len(self.accept_marked)
            self.notify(f"{count} paper{'s' * (count != 1)} marked" if count else "Marks cleared")
            return
        if self.on_spcs():
            every = {(s, i.number, i.code) for s, mine in self.by_spc().items() for i in mine}
            self.spc_marked = set() if every <= self.spc_marked else every
            count, what = len(self.spc_marked), "issues"
        else:
            rows = self.shown()
            self.marked = set() if rows <= self.marked else self.marked | rows
            count, what = len(self.marked), "issues"
        self.show_marks()
        what = what[:-1] if count == 1 else what
        self.notify(f"{count} {what} marked" if count else "Marks cleared")

    def facets(self, issue: Issue) -> set[str]:
        """The `group:value` options of the Marks dialog an issue matches."""
        color = IGNORED if (issue.number, issue.code) in self.ignored else ICONS[issue.severity]
        found = {f"color:{color}", f"check:{issue.code.split(':')[0]}"}
        if issue.severity == GREEN:
            return found
        commented, emailed = self.last_sent(issue, "comment"), self.last_sent(issue, "email")
        if not commented:
            found.add("sent:uncommented")
        if not emailed:
            found.add("sent:unemailed")
        if not (commented or emailed):
            found.add("sent:unsent")
        return found

    def action_mark_some(self) -> None:
        on_spcs = self.on_spcs()
        items: dict[tuple, Issue]
        if on_spcs:
            items = {(s, i.number, i.code): i for s, mine in self.by_spc().items() for i in mine}
        else:
            rows = self.query_one("#issues", DataTable).rows
            items = {(i.number, i.code): i for i in (self.issues[int(k.value or 0)] for k in rows)}
        facets = {key: self.facets(i) for key, i in items.items()}
        counts = Counter(f for found in facets.values() for f in found)
        labels = {code: label for code, label, _ in legend(self.config)}
        labels |= {code: label for code, label, _ in legend(self.config, documents.DOCUMENT_CHECKS)}
        labels["ok"] = "All checks pass"
        sent = {"unsent": "never commented on nor emailed", "uncommented": "never commented on",
                "unemailed": "never emailed"}  # fmt: skip
        colors = {ICONS[RED]: "serious, needs you", ICONS[YELLOW]: "needs SPC attention",
                  ICONS[GREEN]: "no process issue", IGNORED: "ignored"}  # fmt: skip
        options = [(f"{icon} {what}", f"color:{icon}") for icon, what in colors.items()]
        options += [(what, f"sent:{k}") for k, what in sent.items()]
        options += [
            (f"{labels.get(f[6:], f[6:])}  {f[6:]}", f) for f in sorted(counts) if f[:6] == "check:"
        ]
        options = [(f"{label}  ({counts[f]})", f) for label, f in options if counts[f]]

        def chosen(picked: set[str] | None) -> None:
            if picked is None:
                return
            groups = {p.split(":")[0] for p in picked}
            marked = {
                key
                for key, found in facets.items()
                if picked
                and all(any(p in found for p in picked if p.startswith(f"{g}:")) for g in groups)
            }
            if on_spcs:
                self.spc_marked = marked
            else:
                self.marked = marked
            self.show_marks()
            count = len(marked)
            self.notify(f"{count} issue{'s' * (count != 1)} marked" if count else "Marks cleared")

        self.push_screen(Marks(options), chosen)

    def action_actions(self) -> None:
        tab = self.query_one(TabbedContent).active
        if tab not in MENU:
            self.notify("Nothing to act on in this tab")
            return
        if tab == "spcs-tab":
            if not (by_spc := self.spc_chosen()):
                return
            scope = next(iter(by_spc)) if len(by_spc) == 1 else f"{len(by_spc)} SPCs"
        else:
            if not (numbers := self.scope()):
                return
            scope = numbered(numbers)
        choices = [
            (title, help.rsplit("[", 1)[1].rstrip("]"), action)
            for title, help, action in COMMANDS
            if action in MENU[tab]
        ]

        def chosen(action: str | None) -> None:
            if action:
                self.call_later(self.run_action, action)

        self.push_screen(Actions(f"Act on {scope}", choices), chosen)

    def get_system_commands(self, screen: Screen) -> Iterable[SystemCommand]:
        yield from super().get_system_commands(screen)
        if screen.query("#issues"):  # the main screen, where the actions apply
            for title, help, action in COMMANDS:
                if self.in_tab(action.split("(")[0]):
                    yield SystemCommand(title, help, partial(self.run_action, action))

    def in_tab(self, action: str) -> bool:
        """Whether the tab shown offers the action."""
        return action in EVERYWHERE or action in TAB_ACTIONS[self.query_one(TabbedContent).active]

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool:
        # While a job runs, the UI only allows quitting; the table's actions need the table
        if isinstance(self.screen, Busy):
            return action == "quit"
        if action not in TABLE_ACTIONS:
            return True
        return bool(self.screen.query("#issues")) and self.in_tab(action)

    def online(
        self,
        label: str,
        job: Job,
        done: Callable[[Any], object],
        credentials: Any = None,
        offline: bool = False,
    ) -> None:
        """Runs `job` in the background behind a Busy dialog, signing in first unless `offline`
        (then the job gets no client)."""
        busy = Busy(label)
        self.push_screen(busy)
        self.run_online(busy, label, job, done, credentials, offline)

    @work(thread=True)
    def run_online(
        self,
        busy: Busy,
        label: str,
        job: Job,
        done: Callable[[Any], object],
        credentials: Any,
        offline: bool,
    ) -> None:
        def progress(count: int, total: int) -> None:
            if core.INTERRUPT.is_set():
                raise core.Interrupted
            self.call_from_thread(busy.progress, count, total)

        core.INTERRUPT.clear()
        handler, level = DialogLog(self, busy), logger.level
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)  # per-paper steps go to the dialog, not the terminal
        try:
            client = None if offline else core.resume(self.config)
            if client is None and not offline:
                env = (os.environ.get("OPENREVIEW_USERNAME"), os.environ.get("OPENREVIEW_PASSWORD"))
                credentials = credentials or (env if all(env) else None)
                if credentials is None:
                    self.call_from_thread(busy.dismiss)
                    self.call_from_thread(self.ask_login, label, job, done)
                    return
                client = self.call_from_thread(self.sign_in, credentials)
            result = job(client, progress)
        except core.Interrupted:
            self.call_from_thread(busy.dismiss)
            self.call_from_thread(self.action_reload)  # show what was done before stopping
            message = f"{label.rstrip('…')} interrupted: completed steps are kept"
            self.call_from_thread(self.notify, message, severity="warning")
            return
        except Exception as e:  # shown to the user; the app keeps running
            self.call_from_thread(busy.dismiss)
            self.call_from_thread(self.notify, f"{label} failed: {e}", severity="error")
            return
        finally:
            logger.removeHandler(handler)
            logger.setLevel(level)
        self.call_from_thread(busy.dismiss)
        self.call_from_thread(done, result)

    def sign_in(self, credentials: tuple[str, str]) -> Any:
        """Logs in with the app suspended: openreview-py asks for any multi-factor code in the
        terminal, which the app would otherwise hide (leaving the login stuck)."""
        try:
            with self.suspend():
                print("Signing in to OpenReview: answer any multi-factor prompts here")
                # Textual resumes only if the block exits normally: a failed login (e.g. a
                # wrong password) raised in here would leave the app suspended, stuck
                try:
                    return core.login(self.config, *credentials)
                except Exception as e:
                    error = e
        except SuspendNotSupported:  # e.g. headless: no terminal to prompt in anyway
            return core.login(self.config, *credentials)
        raise error

    def ask_login(self, label: str, job: Job, done: Callable[[Any], object]) -> None:
        def signed_in(credentials: tuple[str, str] | None) -> None:
            if credentials:
                self.online(label, job, done, credentials)

        self.push_screen(Login(), signed_in)

    def action_sync(self) -> None:
        def done(result: tuple[Path, list[str]]) -> None:
            # the papers' text may have changed: area scores again, from the cache (papers
            # whose current text is not embedded yet stay unscored until k)
            self.area_results = None
            self.action_reload()
            if self.query_one(TabbedContent).active == "areas-tab":
                self.score_areas(cache_only=True)
            self.notify("\n".join([*result[1], "Synced with OpenReview"]))

        self.online(
            "Syncing with OpenReview…",
            lambda client, progress: core.sync(self.config, client, progress),
            done,
        )

    def with_attachment(self, number: int, key: str, then: Callable[[Path], object]) -> None:
        """Calls `then` with a paper's attachment, downloading it first only if needed."""
        field = self.config[key]
        try:
            (record,) = core.records(number)
        except FileNotFoundError:
            self.notify(f"#{number} is not cached: press s to sync", severity="error")
            return
        path = papers.attachment(record, field, core.DIR_PAPERS)
        if path is None:
            self.notify(f"#{number} has no {field}")
        elif path.is_file():
            then(path)
        else:
            self.online(
                f"Downloading {field} of #{number}…",
                lambda client, _: papers.download(client, record, field, core.DIR_PAPERS),
                then,
            )

    def action_view_pdf(self) -> None:
        if issue := self.selected():
            self.with_attachment(issue.number, "field_pdf", papers.os_open)

    def action_folder(self) -> None:
        if issue := self.selected():
            folder = core.DIR_PAPERS / str(issue.number)
            if folder.is_dir():
                papers.os_open(folder)
            else:
                self.notify(f"#{issue.number} is not cached: press s to sync", severity="error")

    def action_download(self, key: str) -> None:
        if not (numbers := self.scope()):
            return
        field = self.config[key]
        if len(numbers) == 1:  # one paper: show it, downloading first only if needed
            self.with_attachment(numbers[0], key, lambda path: self.push_screen(Attachment(path)))
            return

        def job(client: Any, progress: Callable[[int, int], None]) -> tuple[int, list[str]]:
            records, found, failures = core.records(*numbers), 0, []
            progress(0, len(records))
            downloads = core.download_each(client, records, field)
            for count, (record, path, error) in enumerate(downloads, 1):
                if error:
                    failures.append(f"#{record['number']}: {error}")
                    logger.error("#%s: download failed: %s", record["number"], error)
                else:
                    found += path is not None
                    logger.debug("#%s: %s", record["number"], path.name if path else f"no {field}")
                progress(count, len(records))  # may stop the job here
            return found, failures

        def done(result: tuple[int, list[str]]) -> None:
            found, failures = result
            summary = f"{found} of {len(numbers)} papers have {field}: cached"
            self.notify(
                "\n".join([*failures, summary]), severity="error" if failures else "information"
            )

        self.online(f"Downloading {field} of {len(numbers)} papers…", job, done)

    def action_inspect(self) -> None:
        if not (numbers := self.scope()):
            return
        try:
            records = core.records(*numbers)
        except FileNotFoundError as e:
            self.notify(f"Not cached: {e.filename}. Press s to sync", severity="error")
            return

        def job(client: Any, progress: Callable[[int, int], None]) -> list[str]:
            failures = []
            progress(0, len(records))
            results = core.inspect_each(records, self.config, lambda: client)
            for count, (record, found, error) in enumerate(results, 1):
                if error:
                    failures.append(f"#{record['number']}: {error}")
                    logger.error("#%s: not inspected: %s", record["number"], error)
                else:
                    logger.debug("#%s: %d document issues", record["number"], len(found))
                progress(count, len(records))  # may stop the job here
            return failures

        def done(failures: list[str]) -> None:
            self.action_reload()
            ok = len(records) - len(failures)
            self.notify("\n".join([*failures, f"Inspected {ok} of {len(records)} papers"]))
            if len(numbers) == 1 and not failures:
                self.show_details(numbers[0])

        offline = all(documents.downloaded(r, self.config, core.DIR_PAPERS) for r in records)
        label = f"Inspecting {numbered(numbers)}…"
        self.online(label, job, done, offline=offline)

    def action_email(self) -> None:
        if not (numbers := self.scope()):
            return

        def review(form: dict | None) -> None:
            if not form:
                return
            try:
                drafts, unreachable = outreach.direct(
                    core.records(*numbers), **form, since=self.config["deadline_reviews"]
                )
            except FileNotFoundError as e:
                self.notify(f"Not cached: {e.filename}. Press s to sync", severity="error")
                return
            if not drafts:
                self.notify(f"No {form['role']} to email")
                return
            self.send(drafts, unreachable)

        self.push_screen(Email(numbered(numbers)), review)

    # The Areas tab: each paper's share of each area, sortable on several columns

    def area_settings(self) -> "tuple[dict[str, dict], models.Settings] | None":
        try:
            rubrics = areas.load(core.DIR_RUBRICS)
            return rubrics, models.settings(self.config, **self.embeddings_given)
        except ValueError as e:
            self.notify(f"Area scores: {e}", severity="error")
            return None

    def score_areas(self, cache_only: bool) -> None:
        """Scores every cached paper; `cache_only` never asks the endpoint (papers not embedded
        yet stay unscored), nor does --cache-only. No OpenReview sign-in: all is local."""
        cache_only = cache_only or self.cache_only
        if (found := self.area_settings()) is None:
            return
        rubrics, s = found
        include, records = self.area_include, core.records()
        self.area_results = self.area_results or {}  # tried: opening the tab won't retry

        def job(client: Any, progress: Callable[[int, int], None]) -> Any:
            directories = (core.DIR_PAPERS, core.DIR_EMBEDDINGS)
            try:
                return areas.score(
                    records,
                    rubrics,
                    s,
                    include,
                    self.config,
                    directories,
                    cache_only,
                    progress,
                    labels=dict(self.labels),
                )
            except models.NotEmbedded:  # cache only, the areas not embedded yet: nothing scored
                return {}, []

        def done(result: tuple[dict[int, dict], list[str]]) -> None:
            self.area_results, failures = result
            self.area_about = (
                f"{s.model}, {'+'.join(include)}; rubrics {areas.fingerprint(rubrics)}; nearest "
                f"{self.config['areas_top_k']}, temperature {self.config['areas_temperature']}"
            )
            self.area_codes = list(rubrics)
            self.fill_areas()
            self.fill_acceptance()  # its best areas
            if failures and not cache_only:
                more = f" (and {len(failures) - 1} more)" if len(failures) > 1 else ""
                self.notify(f"Not scored: {failures[0]}{more}", severity="warning")

        label = "Loading area scores…" if cache_only else f"Scoring areas of {len(records)} papers…"
        self.online(label, job, done, offline=True)

    @on(TabbedContent.TabActivated)
    def tab_activated(self, event: TabbedContent.TabActivated) -> None:
        self.refresh_bindings()  # the footer shows what this tab offers
        if event.pane.id == "areas-tab" and self.area_results is None:
            self.score_areas(cache_only=True)
        if event.pane.id == "acceptance-tab" and self.area_results is None:
            self.score_areas(cache_only=True)  # what the spreadsheet's area concerns need
        if event.pane.id == "scores-tab" and self.review_results is None:
            self.score_reviews(cache_only=True)

    def action_score_areas(self) -> None:
        if self.query_one(TabbedContent).active == "scores-tab":
            self.score_reviews(cache_only=False)
            return
        options = [(n, n, n in self.area_include) for n in areas.INCLUDE]

        def chosen(picked: set[str] | None) -> None:
            if picked:
                self.area_include = tuple(n for n in areas.INCLUDE if n in picked)
                self.score_areas(cache_only=False)

        title = "What of each paper to embed (paper data only goes to local endpoints)"
        self.push_screen(Marks(options, title, "Score", None), chosen)

    def action_hide_areas(self) -> None:
        codes = self.area_codes
        if not codes:
            if (found := self.area_settings()) is None:
                return
            codes = list(found[0])
        options = [(c, c, c not in self.area_view["hidden"]) for c in codes]

        def chosen(shown: set[str] | None) -> None:
            if shown is not None:
                self.area_view["hidden"] = [c for c in codes if c not in shown]
                core.save_areas_view(self.area_view)
                self.fill_areas()

        self.push_screen(Marks(options, "Areas to show", "Show", None), chosen)

    def sort_areas(self, column: str) -> None:
        """Makes `column` the first sort key (again: flips its direction), keeping two more."""
        spec = list(self.area_view["sort"])
        if spec and spec[0][0] == column:
            spec[0] = (column, not spec[0][1])
        else:
            descending = column not in ("number", "title", "best", "meta")
            spec = [(column, descending)] + [x for x in spec if x[0] != column]
        self.area_view["sort"] = spec[:3]
        core.save_areas_view(self.area_view)
        self.fill_areas()

    def fill_areas(self) -> None:
        table = self.query_one("#areas", DataTable)
        table.clear(columns=True)
        if self.latest is None or self.area_results is None:
            return
        by_number = {r["number"]: r for r in core.records()}
        self.area_rows = areas.ordered(
            areas.rows(self.latest, by_number, self.area_results, self.labels),
            self.area_view["sort"],
        )
        shown = [c for c in self.area_codes if c not in self.area_view["hidden"]]
        rank = {c: (i, d) for i, (c, d) in enumerate(self.area_view["sort"], 1)}
        # the summary first, so it stays in view; then each area's share
        columns = [
            ("number", "#"), ("title", "Title"), ("best", "Best"), ("margin", "Margin"),
            ("label", "Label"), ("reviews", "Reviews"), ("rating", "Rating"), ("spread", "±"),
            ("confidence", "Conf."), ("meta", "Meta"),
        ] + [(c, c) for c in shown]  # fmt: skip
        for key, label in columns:
            if key in rank:
                label += f" {'▼' if rank[key][1] else '▲'}{rank[key][0]}"
            table.add_column(label, key=key)
        for row in self.area_rows:
            title = row["title"] or ""
            cells: list[Any] = [str(row["number"]), title[:24] + "…" * (len(title) > 24)]
            figure = lambda v: "—" if v is None else f"{v:.1f}"  # noqa: E731
            margin = row.get("margin")
            cells += [
                row.get("best") or "—",
                "—" if margin is None else f"{round(margin * 100):>3}",
                Text(
                    row["label"] or "—",
                    ""
                    if not row["label"]
                    else "green"
                    if row["label"] == row.get("best")
                    else "yellow",
                ),
                f"{row['reviews']}/{row['reviewers']}",
                figure(row["rating"]),
                figure(row["spread"]),
                figure(row["confidence"]),
                row["meta"] or "—",
            ]
            for code in shown:
                share = row.get(code)
                style = f"on rgb(20,{int(40 + 160 * share)},70)" if share is not None else ""
                cells.append(
                    Text(f"{round(share * 100):>3}" if share is not None else "  —", style)
                )
            table.add_row(*cells, key=str(row["number"]))
        self.show_area_row()

    def area_row(self) -> dict | None:
        table = self.query_one("#areas", DataTable)
        if not table.row_count:
            return None
        row = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        return next((r for r in self.area_rows if str(r["number"]) == row.value), None)

    @on(DataTable.RowHighlighted, "#areas")
    @mounted
    def show_area_row(self) -> None:
        if (row := self.area_row()) is None:
            note = "Shares of each paper in %: k scores, h hides areas, headers sort"
            self.query_one("#area-detail", Static).update(f"{self.area_about}\n{note}")
            return
        text = Text(f"#{row['number']}  {row['title'] or ''}\n", "bold")
        rating = "—" if row["rating"] is None else f"{row['rating']:.1f} ± {row['spread']:.1f}"
        conf = "—" if row["confidence"] is None else f"{row['confidence']:.1f}"
        text.append(f"Reviews {row['reviews']}/{row['reviewers']} · rating {rating}")
        text.append(f" · confidence {conf} · meta-review {row['meta'] or '—'}\n")
        if row["label"]:
            text.append(f"Your label: {row['label']}\n")
        text.append("\n")
        result = (self.area_results or {}).get(row["number"])
        if result is None:
            text.append("Not scored: press k to score")
        else:
            ranked = sorted(result["shares"].items(), key=lambda cs: (-cs[1], cs[0]))
            for code, share in ranked[:3]:
                similarity = result["similarities"][code]
                text.append(f"{code} {round(share * 100)}% (similarity {similarity:.3f})\n", "bold")
                for cos, topic in result["nearest"][code]:
                    text.append(f"  {cos:.3f}  {textwrap.shorten(topic, 150)}\n")
                for held in result.get("rules", {}).get(code, []):
                    text.append(f"  rule: {textwrap.shorten(held, 150)}\n", "cyan")
        text.append(
            f"\n{self.area_about}; {areas.agreement(self.area_results or {}, self.labels)}", "dim"
        )
        self.query_one("#area-detail", Static).update(text)

    @on(DataTable.RowSelected, "#areas")
    def area_selected(self) -> None:
        if row := self.area_row():
            self.show_details(row["number"])

    def give_label(self, number: int, code: str | None) -> None:
        """Labels the paper, then rescores from the cache: labelled papers join their areas."""
        self.labels = core.label(number, code)
        self.notify(f"#{number}: labelled {code}" if code else f"#{number}: label removed")
        self.score_areas(cache_only=True)

    def action_label_area(self) -> None:
        if (row := self.area_row()) is None:
            return
        result = (self.area_results or {}).get(row["number"])
        ranked = areas.ranking(result) if result else self.area_codes
        choices = [
            (f"{c} {round(result['shares'][c] * 100)}%" if result else c, "", c) for c in ranked
        ] + [("Remove the label", "", "-")] * bool(row["label"])

        def chosen(code: str | None) -> None:
            if code:
                self.give_label(row["number"], None if code == "-" else code)

        self.push_screen(Actions(f"The area of #{row['number']}", choices), chosen)

    def action_confirm_area(self) -> None:
        if (row := self.area_row()) is None:
            return
        if not row.get("best"):
            self.notify(f"#{row['number']} is not scored: press k", severity="warning")
            return
        self.give_label(row["number"], row["best"])

    # The Reviews tab: each review against the review rubric

    def score_reviews(
        self, cache_only: bool, then: "Callable[[set, set], None] | None" = None
    ) -> None:
        """Scores every cached review; `cache_only` never asks the endpoint (reviews not embedded
        yet stay unscored), nor does --cache-only. Reviews only go to local endpoints. `then`
        gets the poor reviews before and after."""
        cache_only = cache_only or self.cache_only
        try:
            rubric = reviewing.load(core.FILE_REVIEW_RUBRIC)
            s = models.settings(self.config, **self.embeddings_given)
        except ValueError as e:
            self.notify(f"Review rubric: {e}", severity="error")
            return
        records = core.records()
        self.review_records = {r["number"]: r for r in records}
        for record in records:
            for note in replies(record, "review"):
                name = note["signatures"][0].removeprefix(record["prefix"])
                url = self.config["url_forum"] + record["id"]
                url += f"&noteId={note['id']}" if note.get("id") else ""
                self.review_notes[(record["number"], name)] = (url, papers.fields(note["content"]))
        before = self.review_results or []
        self.review_results = before  # tried: opening the tab won't retry

        def job(client: Any, progress: Callable[[int, int], None]) -> Any:
            directory = core.DIR_EMBEDDINGS
            try:
                return reviewing.score(
                    records, rubric, s, self.config, directory, cache_only, progress
                )
            except models.NotEmbedded:  # cache only, the rubric not embedded yet: none scored
                return [], []

        def done(result: tuple[list[dict], list[str]]) -> None:
            self.review_results, failures = result
            self.review_rubric = rubric
            self.review_about = f"{s.model}; review rubric {reviewing.fingerprint(rubric)}"
            self.fill_reviews()
            if failures and not cache_only:
                more = f" (and {len(failures) - 1} more)" if len(failures) > 1 else ""
                self.notify(f"Not scored: {failures[0]}{more}", severity="warning")
            if then:
                keys = lambda found: {  # noqa: E731
                    (r["number"], r["name"]) for r in reviewing.poor(found, self.config)
                }
                then(keys(before), keys(self.review_results))

        label = "Loading review scores…" if cache_only else "Scoring the reviews…"
        self.online(label, job, done, offline=True)

    def fill_reviews(self) -> None:
        table = self.query_one("#scores", DataTable)
        table.clear()
        found = self.review_results or []
        poor = reviewing.poor(found, self.config)
        rest = sorted(
            (r for r in found if r not in poor), key=lambda r: (r["score"], r["number"], r["name"])
        )
        self.review_rows = poor + rest
        for r in self.review_rows:
            key = (r["number"], r["name"])
            missing = [k for k, v in r["criteria"].items() if not v["met"] and k not in r["alerts"]]
            table.add_row(
                MARK if key in self.review_marked else "",
                str(r["number"]),
                next((e["at"][5:10] for e in self.commented(*key)), ""),
                r["name"],
                # *: judged by the rules alone, not embedded yet
                Text(
                    f"{r['score']:>4.0%}" + ("" if r.get("embedded", True) else "*"),
                    "yellow" if r in poor else "",
                ),
                Text(", ".join(r["alerts"]) or "—", "yellow" if r["alerts"] else ""),
                str(r["words"]),
                str(r["rating"] or "—")[:10],
                ", ".join(missing),
                key=f"{key[0]}:{key[1]}",
            )
        self.show_review_row()

    def commented(self, number: int, group: str) -> list[dict]:
        """Comments from this app on a paper's review (Reviewer_aB3x), newest first: those
        listing it as a poor review, as replies to it do."""
        code = [number, f"{reviewing.CODE}:{group}"]
        return [
            e
            for e in self.sent
            if e["kind"] == "comment" and e["status"] == "sent" and code in e.get("issues", [])
        ]

    def reached(self, number: int, group: str) -> list[dict]:
        """What reached a paper's reviewer (Reviewer_aB3x) from this app, newest first."""
        record = self.review_records.get(number)
        return [e for e in self.sent if record and papers.reached(e, record, group)]

    def review_row(self) -> dict | None:
        table = self.query_one("#scores", DataTable)
        if not table.row_count:
            return None
        row = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        return next(
            (r for r in self.review_rows if f"{r['number']}:{r['name']}" == row.value), None
        )

    @on(DataTable.RowHighlighted, "#scores")
    @mounted
    def show_review_row(self) -> None:
        detail = self.query_one("#score-detail", Static)
        if (row := self.review_row()) is None:
            note = (
                "k scores each review against the review rubric (reviews only go to local "
                "endpoints); space marks reviews, c comments on them"
            )
            detail.update(f"{self.review_about}\n{note}")
            return
        text = Text(f"#{row['number']}  {row['name']}\n", "bold")
        text.append(f"{row['score']:.0%} of the rubric · {row['words']} words")
        text.append(f" · rating {row['rating'] or '—'}\n")
        if not row.get("embedded", True):
            text.append("Judged by the rules alone: k embeds the reviews (locally)\n", "yellow")
        text.append("Space marks it, c comments: to its reviewer, what to address and how\n")
        about = self.commented(row["number"], row["name"])
        text.append("Comments on this review from this app:\n", "bold")
        reached_lines(text, about)
        others = [e for e in self.reached(row["number"], row["name"]) if e not in about]
        text.append("Anything else from this app that reached its reviewer:\n", "bold")
        reached_lines(text, others)
        text.append("\n")
        for c in self.review_rubric.get("criteria", []):
            verdict = row["criteria"].get(c["key"])
            if verdict is None:
                continue
            alert = c.get("alert") and not verdict["met"]
            icon = "✓" if verdict["met"] else "⚠" if alert else "✗"
            margin = "" if verdict["margin"] is None else f" ({verdict['margin']:+.3f})"
            style = "green" if verdict["met"] else "yellow" if alert else "red"
            text.append(f"{icon} {c['name']}{margin}\n", style)
            if verdict["evidence"]:
                text.append(f"    “{textwrap.shorten(verdict['evidence'], 150)}”\n", "dim")
            for held in verdict["rules"]:
                text.append(f"    rule: {textwrap.shorten(held, 150)}\n", "cyan")
            if not verdict["met"]:
                text.append(f"    {textwrap.shorten(c['advice'], 200)}\n", "italic")
        _, fields = self.review_notes.get((row["number"], row["name"]), ("", []))
        text.append("\n── The review (o opens it on OpenReview) ──\n", "bold")
        for key, value in fields:
            text.append(f"{key}: ", "bold")
            text.append(f"{value}\n\n")
        text.append(f"{self.review_about}", "dim")
        detail.update(text)

    def comment_reviews(self) -> None:
        """Comments on the marked reviews, else the selected one: to the SPC, or replying to
        each review."""
        chosen = [r for r in self.review_rows if (r["number"], r["name"]) in self.review_marked]
        if not chosen and (row := self.review_row()):
            chosen = [row]
        if not chosen:
            return
        records = core.records()

        def issues(readers: list[str]) -> list[Issue]:
            # to each review's reviewer: what it misses, with the suggested actions
            advice = papers.READER_REVIEW_AUTHORS in readers
            rubric, latest = self.review_rubric, self.latest
            return reviewing.issues(chosen, rubric, records, latest, self.config, advice)

        numbers = sorted({r["number"] for r in chosen})
        compose = self.commenter(issues, records, numbers)
        scope = f"{len(chosen)} reviews of {numbered(numbers)}"
        self.push_screen(CommentForm(scope, about_reviews=True), compose)

    # The Rubrics tab: one YAML rubric per area, edited in place; then the review rubric

    def fill_rubrics(self) -> None:
        table, note = self.query_one("#rubrics", DataTable), self.query_one("#rubric-note", Static)
        table.clear()
        try:
            self.rubrics = areas.load(core.DIR_RUBRICS)
        except ValueError as e:
            note.update(Text(str(e), "red"))
            return
        select = self.query_one("#accept-area", Select)
        chosen = self.area_view["mine"] or self.config["acceptance_area"]
        select.set_options((code, code) for code in self.rubrics)
        if chosen in self.rubrics:
            select.value = chosen
        yours = {f.stem for f in core.DIR_RUBRICS.glob("*.yaml")}
        for code, r in self.rubrics.items():
            copy = ("yours" if code in yours else "shipped") + (", edited" * areas.edited(r))
            counts = (len(r["topics"]), len(r["exemplars"]), len(r["rules"]))
            table.add_row(code, copy, *counts, r["area"], key=code)
        try:
            self.review_rubric = reviewing.load(core.FILE_REVIEW_RUBRIC)
        except ValueError as e:
            note.update(Text(str(e), "red"))
        else:
            criteria = self.review_rubric["criteria"]
            copy = "yours" if core.FILE_REVIEW_RUBRIC.is_file() else "shipped"
            examples = sum(len(c["meets"]) + len(c["short"]) for c in criteria)
            rules_ = sum(len(c["rules"]) for c in criteria)
            name = f"{len(criteria)} criteria: {self.review_rubric['name']}"
            table.add_row(REVIEWS, copy, "—", examples, rules_, name, key=REVIEWS)
        codes = [*self.rubrics, REVIEWS]
        if self.rubric_code in codes:  # stay on the rubric being edited
            table.move_cursor(row=codes.index(self.rubric_code))

    def rubric_text(self, code: str) -> str:
        """A rubric as saved, in YAML."""
        return areas.dump(self.review_rubric if code == REVIEWS else self.rubrics[code])

    def has_rubric(self, code: str | None) -> bool:
        return code in self.rubrics or (code == REVIEWS and bool(self.review_rubric))

    @on(DataTable.RowHighlighted, "#rubrics")
    @mounted
    def show_rubric(self, event: DataTable.RowHighlighted) -> None:
        code = str(event.row_key.value)
        if code == self.rubric_code or not self.has_rubric(code):
            return
        self.rubric_code = code
        editor = self.query_one("#rubric-editor", TextArea)
        editor.load_text(self.rubric_drafts.get(code) or self.rubric_text(code))
        draft = " (unsaved edits)" if code in self.rubric_drafts else ""
        self.query_one("#rubric-note", Static).update(
            f"{code}{draft}: ctrl+s checks and saves it, then shows what it changed; ctrl+r reverts"
        )

    @on(TextArea.Changed, "#rubric-editor")
    def rubric_changed(self, event: TextArea.Changed) -> None:
        code = self.rubric_code
        if code is None or not self.has_rubric(code):
            return
        if event.text_area.text != self.rubric_text(code):
            self.rubric_drafts[code] = event.text_area.text
        else:
            self.rubric_drafts.pop(code, None)

    def action_leave_editor(self) -> None:
        """Escape in the rubric editor: back to the list, where t and the other keys work."""
        if isinstance(self.focused, TextArea) and self.focused.id == "rubric-editor":
            self.query_one("#rubrics", DataTable).focus()

    def action_revert_rubric(self) -> None:
        if (code := self.rubric_code) is None:
            return
        self.rubric_drafts.pop(code, None)
        self.query_one("#rubric-editor", TextArea).load_text(self.rubric_text(code))
        self.query_one("#rubric-note", Static).update(f"{code}: reverted to the saved rubric")

    def action_save_rubric(self) -> None:
        if (code := self.rubric_code) is None:
            return
        note = self.query_one("#rubric-note", Static)
        if code == REVIEWS:
            self.save_review_rubric()
            return
        try:
            rubric = areas.read(self.query_one("#rubric-editor", TextArea).text, code)
        except ValueError as e:
            note.update(Text(f"{code} not saved: {e}", "red"))
            return
        before = dict(self.rubrics)
        after = before | {code: rubric}
        areas.save(rubric, core.DIR_RUBRICS)
        self.rubric_drafts.pop(code, None)
        self.rubrics = after
        self.fill_rubrics()
        note.update(f"{code} saved")
        if after == before or (found := self.area_settings()) is None:
            return
        s, include, labels = found[1], self.area_include, dict(self.labels)

        def job(client: Any, progress: Callable[[int, int], None]) -> Any:
            return areas.revise(
                before,
                after,
                core.records(),
                labels,
                s,
                include,
                self.config,
                (core.DIR_PAPERS, core.DIR_EMBEDDINGS),
                self.cache_only,
            )

        def done(result: tuple[list[str], dict[int, dict]]) -> None:
            lines, self.area_results = result
            self.area_codes = list(after)
            self.area_about = (
                f"{s.model}, {'+'.join(include)}; rubrics {areas.fingerprint(after)}; nearest "
                f"{self.config['areas_top_k']}, temperature {self.config['areas_temperature']}"
            )
            self.fill_areas()
            note.update("\n".join([f"{code} saved. What the edit changed:", *lines]))

        self.online(f"Checking the edit of {code}…", job, done, offline=True)

    def save_review_rubric(self) -> None:
        """Checks and saves the edited review rubric; once reviews were scored, rescores them
        and says which became poor, or stopped being."""
        note = self.query_one("#rubric-note", Static)
        try:
            rubric = reviewing.read(self.query_one("#rubric-editor", TextArea).text)
        except ValueError as e:
            note.update(Text(f"{REVIEWS} not saved: {e}", "red"))
            return
        changed = rubric != self.review_rubric
        reviewing.save(rubric, core.FILE_REVIEW_RUBRIC)
        self.rubric_drafts.pop(REVIEWS, None)
        self.fill_rubrics()
        note.update(f"{REVIEWS} saved")
        if not changed or not self.review_results:
            return

        def then(before: set, after: set) -> None:
            listed = lambda keys: ", ".join(f"#{n} {name}" for n, name in sorted(keys))  # noqa: E731
            lines = [f"{REVIEWS} saved. Poor reviews: {len(before)} -> {len(after)}"]
            if after - before:
                lines.append(f"Now poor: {listed(after - before)}")
            if before - after:
                lines.append(f"No longer poor: {listed(before - after)}")
            note.update("\n".join(lines))

        self.score_reviews(cache_only=self.cache_only, then=then)
