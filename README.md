# AAMAS Review Monitor

**The review process of a hundred papers, on one screen.**

AAMAS Review Monitor is a command-line and terminal tool for Senior Area Chairs of
[AAMAS 2027](https://warwick.ac.uk/fac/sci/dcs/aamas2027/). It reads, from OpenReview, the papers
you supervise, then runs a few dozen checks on how their reviewing is going. Out comes a short,
prioritised list of what needs you today, grouped by the SPC (Area Chair) who can act on it.
Papers where everything is on track stay out of your way.

![The action queue: every paper, one row per issue, worst first](docs/tui-queue.svg)

- **Every paper, every day, in seconds.** Assignments, missing and late reviews, short or
  recycled reviews, disagreements nobody is discussing, unacknowledged rebuttals, quiet SPCs,
  missing or inconsistent meta-reviews. The checks follow the AAMAS 2027 calendar.
- **Know whom to nudge.** Issues are grouped by SPC, and a reviewer late on several of your papers
  shows up once, so one reminder covers them all. Each sync also tells you what got resolved
  since the last one.
- **Submission policy at scale.** On request, it inspects PDFs and supplementary zips for the
  page limit (appendices included), the AAMAS 2027 template, anonymity leaks, missing code, and
  OpenReview metadata that doesn't match the PDF.
- **Everything at hand.** A paper's metadata, checks and reviews (reviewers kept anonymous), its
  PDF text and its supplementary file tree, without leaving the terminal.
- **Reminders that write themselves.** Each SPC can get one digest of every open issue on their
  papers. Ready-made templates cover late SPCs, late reviewers and approaching deadlines. Every
  message is previewed, and can be edited, before anything is sent, and all of it goes through OpenReview's own
  messaging. A paper's issues can also be posted as a comment on its forum.
- **A record of every nudge.** Every email and comment the app sends is kept in a history, and
  shown on the paper and the SPC it concerns, so nobody gets the same reminder twice by accident.

![Paper details: metadata, every check, reviews](docs/tui-details.svg)

![The SPCs tab: each SPC's papers and open issues, ready for a digest](docs/tui-spcs.svg)

![The History tab: every email and comment sent from the app](docs/tui-history.svg)

## Automatic, deterministic, and on your machine

AAMAS 2027 forbids sharing submissions with AI systems and using AI to evaluate them. This
tool is built around that rule:

- **Every check is plain Python.** No language model, no randomness: the same data always gives
  the same flags, and each flag comes with the rule that raised it (`legend`).
- **Nothing is sent anywhere.** Data goes from OpenReview to `~/.aamas-review-monitor/` on your
  disk (mode 0700) and nowhere else. No telemetry.
- **It reads with your own OpenReview permissions** and never changes anything there. The one
  exception is email, and nothing is sent until you type `SEND`.
- **Flags are for people to verify.** The colors describe the health of the reviewing process,
  never the quality of a paper.
  - 🔴 needs you
  - 🟡 needs the SPC's attention
  - 🟢 nothing to do

## Checks

`legend` (or `l` in the terminal UI) prints this list with the thresholds currently in use.
Each flag says where it was found, whenever there is a place to point to: the PDF pages, the
file in the supplementary zip, or the review, by the anonymous name the forum shows
(`Reviewer_aB3x`). That holds in emails and comments too.
Defaults follow the AAMAS 2027 timeline: 50% of reviews by 26 Oct, all by 13 Nov, rebuttal
20–24 Nov, discussion from 25 Nov, acknowledgement by 3 Dec, meta-reviews by 9 Dec.

### Paper checks: automatic, on every sync

| Check | Flags |
|---|---|
| Submission active | 🟡 withdrawn or desk-rejected papers (and skips all other checks for them) |
| SPC assigned | 🔴 no SPC |
| Enough reviewers assigned | 🔴 fewer than 3 reviewers |
| Reviews on track with the milestones | 🟡 fewer than 50% of the reviews in after 26 Oct |
| Enough reviews on schedule | while fewer than 3 reviews are in: 🟡 reviews missing in the last 5 days before the deadline; 🔴 in the last 2 days and once overdue. Original reviewers are due 13 Nov; emergency reviewers (assigned from that day on, by their anonymous group's creation date) 19 Nov, as a separate finding |
| No reviewer behind on several papers | 🟡 a reviewer who owes reviews on 2 or more of your papers lacking 3 reviews |
| Reviews long enough | 🟡 a review under 150 words |
| Reviews written for this paper | 🟡 a review that shares 60% or more of its phrases with the same reviewer's review of another paper |
| No leftover chatbot phrases in reviews | 🟡 a review containing a phrase like "as an AI language model" or "here is a review of" |
| No review dense with chatbot-favoured words | 🟡 a review with 3 or more words like "delve", "intricate", "showcase", and more than 3 per 1000 words |
| Confident reviewers | 🟡 every reviewer's confidence is 2 or lower |
| Ratings within the allowed spread | 🟡 ratings 3 or more points apart |
| No undiscussed disagreement | 🔴 ratings 3 or more apart and no reviewer has commented, from 25 Nov |
| Discussion going | 🟡 from 2 days after the discussion start, no comment since then from the SPC, or from any reviewer; 🔴 from neither, from 2 days before the acknowledgement deadline |
| Discussion within the expected length | 🟡 more comments than one per reviewer plus one per SPC |
| Comments to the SAC answered | 🟡 a comment readable by the SACs but not by reviewers or authors, with no SAC comment replying to it |
| Discussion hidden from the authors | 🔴 a comment by a reviewer, SPC or SAC readable by the authors or the public |
| Rebuttal acknowledged | 🟡 reviewers without the mandatory acknowledgement (also due without a rebuttal), from 2 days before 3 Dec; 🔴 after. Reads the `field_acknowledgement` review field once any reviewer of your papers has filled it; until then, reviewers who neither updated their review nor commented after 24 Nov (or a later rebuttal edit) |
| SPC active in the discussion | 🟡 an SPC silent on all of your papers for 7 days during the discussion |
| Meta-review on schedule | 🔴 no meta-review in the last 2 days before 9 Dec, and after |
| Meta-review long enough | 🟡 a meta-review under 80 words |
| Meta-review considers the rebuttal | 🟡 a rebuttal was submitted and the meta-review never mentions it ("rebuttal", "authors' response", ...) |
| Proceedings and Findings recommendations given | 🟡 either recommendation missing |
| Meta-review in line with the ratings | 🟡 "Strong Accept" for a paper in your bottom quarter by mean rating, "Reject" for one in your top quarter |
| Findings recommendation respects the authors' choice | 🟡 Findings acceptance recommended although the authors opted out |

### Document checks: on request (`inspect`, or `i`)

These use the PDF's text and properties and the supplementary zip's contents. The text is
converted one page at a time, for as many pages as `pdfinfo` counts, so page counts are the
PDF's own and findings about text say on which pages to look ("repository links: … (p. 2, 5)"). Missing files
are downloaded first. Results are cached per uploaded version; a new upload, or an update of
the checks themselves, makes them stale (shown as not run until you inspect again).

| Check | Flags |
|---|---|
| Main text within the page limit | 🔴 text before the references beyond 8 pages; 🟡 more than 8 pages and no References heading found |
| No appendix beyond the page limit | 🔴 an appendix after the references that takes main text plus appendix beyond 8 pages |
| Main text long enough | 🟡 main text under 6 pages |
| US Letter pages | 🔴 any other page size |
| Template fonts, all embedded | 🟡 fonts not embedded, or no Libertine (the template's typeface) |
| AAMAS 2027 template | 🟡 no AAMAS 2027 copyright block on page 1 |
| Anonymous submission mode | 🔴 no "Anonymous Author(s)" on page 1, or a name in the PDF's Author metadata |
| No identifying text | 🟡 emails on page 1, an Acknowledgements section, personal repository links, phrases like "our previous work" |
| OpenReview metadata matches the PDF | 🟡 the OpenReview title or abstract largely missing from the PDF's first pages |
| Supplementary material is one small zip | 🟡 not a zip, or over 25 MB |
| Anonymous supplementary material | 🔴 a `.git` folder; 🟡 home folder paths or emails in its files |
| Code available for the experiments | 🟡 experiments, but no code in the supplementary material and no code link |
| No leftover chatbot phrases | 🟡 a phrase like "as an AI language model", "Certainly! Here is" or "[insert" in the PDF |
| Not dense with chatbot-favoured words | 🟡 3 or more words like "delve", "intricate", "showcase", and more than 3 per 1000 words |

#### Signs of generated text

Four of the checks above look for signs of text written by a chatbot, in reviews and in PDFs.
They are plain string matching against two lists you can read and edit:
[`ai_phrases.txt`](aamas_review_monitor/resources/ai_phrases.txt) (phrases people rarely write,
like "as an AI language model") and [`ai_words.txt`](aamas_review_monitor/resources/ai_words.txt)
(words whose use jumped in scientific writing once chatbots spread, like "delve"). No model is
involved and nothing leaves your machine. They never give a probability, because no simple
method can estimate one reliably for a single text:

- **A leftover phrase** is concrete: you can find it in the text and judge it in seconds. Most
  generated text has none, so its absence proves nothing.
- **Many marker words** is a weak hint. Plenty of people, and many non-native writers, write
  like this, so it is only a reason to read the text. The thresholds (`ai_markers_min`,
  `ai_markers_per_1000_max`) are rough guesses: no real reviews or papers were used to tune
  them.

Only the list entries a review matches are kept in snapshots, never its text. AAMAS forbids
using AI to write reviews; what authors may do is up to the venue's policy, so treat a flag on
a paper as a question, not a finding.

Every threshold and date can be changed (see [Configuration](#configuration)). Adding a check
takes one documented function; see [`AGENTS.md`](AGENTS.md).

## Installation

You need Python 3.10 or newer. The document checks also need xpdf's or poppler's command-line
tools (`pdftotext`, `pdfinfo`, `pdffonts`): `brew install xpdf` on macOS, or
`apt install poppler-utils` on Debian and Ubuntu.

```bash
pip install "git+https://github.com/gciatto/aamas-review-monitor.git"
```

To install a fixed release, use its tag, or the wheel attached to the release on
[GitHub](https://github.com/gciatto/aamas-review-monitor/releases) (replace `X.Y.Z`):

```bash
pip install "git+https://github.com/gciatto/aamas-review-monitor.git@X.Y.Z"
pip install https://github.com/gciatto/aamas-review-monitor/releases/download/X.Y.Z/aamas_review_monitor-X.Y.Z-py3-none-any.whl
```

`pipx install …` or `uv tool install …` with the same URLs keeps it in an environment of its
own. The command is `aamas_review_monitor` (also `python -m aamas_review_monitor`).

## Getting started

```bash
aamas_review_monitor sync     # sign in, fetch your papers, take a snapshot
aamas_review_monitor tui      # browse the action queue
aamas_review_monitor report   # or print it
```

The first `sync` asks for your OpenReview credentials, or reads `OPENREVIEW_USERNAME` and
`OPENREVIEW_PASSWORD`. If your account uses multi-factor authentication, the code is asked in
the terminal (the TUI steps aside while signing in). Only the resulting session token is kept, for one week
(`~/.aamas-review-monitor/token`; delete it to sign out). Run `sync` daily. Each run adds a
snapshot, and the report tells you what is new and what got resolved since the previous one.

## Command line

Paper lists (`N ...`) default to all your papers.

| Command | What it does |
|---|---|
| `sync` | Fetch your papers, their reviews and attachments' versions; save a snapshot; report updated PDFs and supplementary material |
| `report [--filter TEXT] [--green] [--csv FILE]` | The action queue by SPC, with changes since the last sync; filter by SPC, `#N`, issue or color; `--green` lists papers without issues too |
| `tui` | The interactive terminal UI |
| `legend [TEXT]` | What each check verifies, with the current thresholds; `TEXT` keeps only the checks mentioning it |
| `show N` / `issues N` | A paper's metadata and issues / only its issues (passed checks included) |
| `reviews N [--reveal]` | Reviews and meta-reviews; reviewers stay anonymous unless `--reveal` |
| `browse N` | Open the paper on OpenReview |
| `folder N` | Print and open the paper's local data folder: record, PDF, supplementary, extracted text, check results |
| `download [N ...] [--supplementary]` | Download PDFs or supplementary material, skipping current copies |
| `attachment N [--supplementary] [--contents] [--open] [--reveal]` | A paper's PDF or zip, downloaded if needed: its path, its text or file list, open it, or show it in Finder/Explorer |
| `inspect [N ...]` | Run the document checks, downloading what is missing |
| `email ROLE [N ...] --subject S --body FILE [--edit]` | Email `reviewers`, `late-reviewers` (originally assigned), `emergency-reviewers` (assigned from the review deadline on) or `spcs`, one message per paper, after you type `SEND` (`--edit`: edit each first) |
| `templates` | List the email and comment templates |
| `outreach TEMPLATE [N ...] [--spc ID ...] [--edit]` | Compose templated emails from the current issues, preview every draft (`--edit`: edit each first), send after you type `SEND` |
| `comment [N ...] [--template KEY] [--readers WHO ...] [--spcs] [--text FILE] [--edit]` | Post each paper's open issues (or a comment template, or the file's text) as a comment on its forum, readable by PCs and SACs and by `--readers` (`spcs`, `reviewers`, `reviewers-submitted`, `late-reviewers`, `emergency-reviewers`, or a `Reviewer_xxxx` group; default: the template's), after you type `SEND` (`--edit`: edit each first) |
| `history [N ...] [--full]` | Emails and comments sent from the app, newest first, optionally only about some papers |
| `ignore [N CODE ...] [--undo]` | Ignore issues of a paper (codes are in brackets in `issues N`), or count them again; without arguments, list the ignored ones |
| `rubrics list` / `show CODE` / `edit CODE` | The area rubrics (one YAML file per area of the call: topics, description, exemplars, rules): list them, print one, or edit your copy in `$EDITOR` (checked on save; then what the edit changed, as in the Rubrics tab) |
| `rubrics check` | Validate the rubrics and embed their topics: where each area's topics land when left out of it, i.e. which areas the rubrics fail to separate |
| `areas [N ...] [--include DATA] [--show CODES] [--sort=COLUMNS] [--csv FILE]` | Each paper's share of each area (%, summing to 100), its best area and margin over the second, reviews done/assigned, mean rating ± spread, mean confidence, meta-review recommendation. Embeds what is missing (paper data only to local endpoints). `--include` picks among `title,keywords,abstract,text,reviews,meta-reviews` (`text`: downloaded PDFs); `--sort=LEARN,-rating` sorts on several columns, a minus for descending; `--show` overrides the areas hidden in the TUI |
| `label [N CODE] [--undo]` | Label a paper with the area you judge right, or remove its label; without arguments, list the labels |
| `prefer [CHOICE N ...] [--csv FILE [--notes-column NAME] [--notes-only]]` | Set the outcome you prefer for papers (`main`, `weak_main`, `findings`, `weak_findings`, `reject`; `none` removes it); without arguments, list your preferences. `--csv` imports them from a CSV whose first three columns are paper number, main vote and Findings vote (`accept`, `weak_accept`, `borderline`, `weak_reject`, `opted_out`, `reject`; borderline, weak reject and opted out count as reject): main if accepted there, else Findings if accepted there, else reject; your notes come from the column named `notes` (or `--notes-column`); `--notes-only` imports only the notes (paper number in the first column), keeping your preferences |
| `review-scores [N ...] [--poor] [--csv FILE]` | Each review against the review rubric, lowest first: its share of the criteria met, its alerts (`!`) and the criteria it misses; `--poor` only the poor ones. Embeds what is missing (reviews only to local endpoints) |
| `rubrics show reviews` / `edit reviews` / `check reviews` | The review rubric: print it, edit your copy in `$EDITOR` (checked on save), or check how well each criterion's examples separate (each left out, judged by the others) |
| `rubrics extract [--url URL] [--force]` | Extract the rubrics from the call's public page (`url_areas`) into your copies, keeping those you have (`--force` replaces them) |

Options that come before the command apply to every OpenReview request. `--rate` caps how
many requests the app makes per second (5 by default, `0` for no cap), so bulk syncs and
downloads stay under OpenReview's rate limits rather than only reacting once they hit them.
`--retries`, `--backoff` and `--backoff-max` set exponential backoff with jitter on rate
limits, server errors and connection failures, honouring `Retry-After`, for reads. The defaults
are 8 retries, a first wait of 1 s and a longest wait of 120 s. Email is never retried, so no
message goes out twice.

The `--embeddings-*` options set the embedding model used for area and review scores; each also comes from
`AAMAS_MONITOR_EMBEDDINGS_<NAME>` (e.g. `AAMAS_MONITOR_EMBEDDINGS_API_KEY`, the only place
besides the command line for a key), then from the config (`embeddings_*`). `--embeddings-vendor`
picks a preset: `ollama` (`http://localhost:11434/v1`, `nomic-embed-text`, the default: `ollama pull nomic-embed-text`) or `openai`;
`--embeddings-url` and `--embeddings-model` override it, for any OpenAI-compatible server.
**Paper data only goes to endpoints that resolve inside `--embeddings-networks`** (IP ranges,
loopback only by default, e.g. `127.0.0.0/8,10.0.0.0/8`): every connection is checked for the
address it actually reached before anything is sent, and such requests follow no redirects and
use no proxies from the environment. The areas' public topics and the review rubric's examples may go anywhere. Embeddings are cached in `cache/embeddings/`, one YAML file per model and text named
after the request's SHA-512, so reruns are identical and free; `--cache-only` never asks the
endpoint. Retries work as above (`--embeddings-retries`, `--embeddings-backoff`,
`--embeddings-backoff-max`).

Area scores: a paper's vector is the mean of its parts (title, keywords and abstract together;
PDF text; reviews; meta-reviews), each embedded in chunks of 300 words, so a long part counts
no more than a short one. Its similarity to an area is the mean of its `areas_top_k` highest
cosine similarities with the area's topics, description and exemplars; a softmax at
`areas_temperature` turns the similarities into shares summing to 100% (lower: the nearest area
takes more). `areas_include` sets what is embedded by default. Every result names the model, the
data included and the rubrics' version.

The shipped rubrics keep each area's topics and description as the call states them, and add
exemplars (descriptions of typical papers) and rules (signature terms, acronyms, cited venues).
On 318 published AAMAS 2026 papers (same 11 areas; areas labelled independently by two
annotators who agreed on 95% of the papers, and with every author who put the code in their
keywords), the best area matched the label for 76% of the 157 held-out papers (top 3: 97%),
against 63% (87%) with the call's text alone, using `nomic-embed-text` on titles, keywords and
abstracts. Small areas (EMAS, HAI, IASI) had too few papers to measure; your labels and edits
are how the rubrics improve for your own batch.

Rubric **rules** add evidence by plain string matching on the paper's local text (never sent
anywhere; the PDF's text if downloaded), for what embeddings miss or get wrong:

```yaml
rules:
- {any: [MARL, multi-agent reinforcement learning], in: [title, abstract], weight: 2}
- {all: [equilibrium, learning], near: 10, none: [argumentation]}  # within 10 words
- {count: '\b(Theorem|Lemma)\b', at_least: 3}                       # regex, case-sensitive
- {cites: [NeurIPS, ICML, ICLR]}                                     # in the references
- {any: [argumentation framework], weight: -2}                       # evidence against
```

Phrases match whole words in any case; `in` picks among `title`, `keywords`, `abstract`,
`text`, `references`, `reviews`, `meta-reviews` (default: the first four). A rule that holds is
worth 1 - 1/2^matches, times its weight (1 by default); an area's rule score is their weighted
mean. When a paper matches at least one rule, a softmax at `areas_temperature_rules` turns the
rule scores into shares, mixed in with weight `areas_weight_rules` (0.3); otherwise its shares
are the embeddings' alone. The Areas tab lists the rules each paper matched, and agreement with
your labels is also given per channel ("embeddings alone", "rules alone": the papers some rule
matched), so you can see whether the rules earn their weight.

### Review rubric

The review rubric ([`resources/review_rubric.yaml`](aamas_review_monitor/resources/review_rubric.yaml),
your copy in `review-rubric.yaml`) lists what a helpful review does, from the AAMAS 2027 reviewer
guidelines (reviews grounded in the submission) and common public ones (NeurIPS, ICLR): it
summarises the paper, talks about this paper, reports strengths and specific weaknesses grounded
in the paper, suggests improvements, asks questions, justifies the rating, positions the work
against prior work, keeps a constructive tone, is balanced, does not merely ask for citations,
and comments on clarity, fit to AAMAS, reproducibility, soundness and the bibliography. Each
criterion has example sentences that meet it and that fall short of it (public text, written for
the rubric), rules like the areas' (on the review's text), a weight and advice for the reviewer:

```yaml
- key: weaknesses
  name: Reports specific weaknesses
  weight: 2
  alert: true            # missing it flags the review, whatever its score
  advice: Name concrete weaknesses and say where they occur ...
  meets: [The convergence proof of Theorem 2 assumes a fixed number of agents, ...]
  short: [The paper lacks novelty., The experiments are not convincing.]
  rules:
  - {count: '(?i)\b(theorem|lemma|table|fig(ure)?|section)\.?\s*\d', at_least: 2}
```

A review is split into sentences, embedded **only by local endpoints** (as for areas). It meets a
criterion when a rule holds, or, if no rule says either way, when one of its sentences is nearer
the `meets` examples than the `short` ones by the criterion's `margin` (default
`reviews_margin_min`; the mean of the `reviews_top_k` nearest of each). A `margin` of 2 leaves the
rules to decide alone, which, measured on public reviews, works better for most criteria. A
`presumed` criterion (tone, balance, citations) is met unless a rule with a negative weight holds
(harsh words, "no weaknesses", "please cite the following") or, unless its margin is 2 (as
shipped), a sentence is nearer its `short` examples by `reviews_margin_alert`. `compare: abstract` meets
the criterion when a sentence comes within `reviews_abstract_min` cosine of the paper's title and
abstract, so a summary of another paper stands out. A review is **poor** when it meets less
than `reviews_rubric_min` (50%) of the criteria by weight, or misses an `alert` one. Every
verdict comes with the sentence that decided it and the rules that held, so you can check it.
Like the area scores, this measures how a review is written, never the paper, and suggests no
decision; the scores stay in your terminal and are never part of snapshots or checks.

## Terminal UI

`tui` has seven tabs (`t` switches between them):

- **Papers:** every paper, with one row per issue and a 🟢 row for each paper without issues.
  The Commented and Emailed columns give the date of the last comment or templated email
  that listed the issue. On terminals at least 120 columns wide, the selected paper's details
  sit beside the list.
- **SPCs:** each SPC with their papers, open issues and 🔴/🟡 counts, worst first, and the selected
  SPC's issues paper by paper, plus what was sent to them.
- **History:** every email and comment sent from the app, newest first, with the full text of
  the selected one.
- **Areas:** each paper's share of each area (%, as a heatmap), its best area and margin, and its
  review figures: reviews done/assigned, mean rating ± spread, mean confidence, meta-review
  recommendation. Click headers to sort: the clicked column decides first (again: reverses it),
  the two before it break ties. Beside the table, the selected paper's three best areas with
  their nearest topics, as evidence. Opening the tab shows cached scores only; `k` embeds the
  rest. The software measures fit to areas; it never scores quality or suggests decisions.
  `b` labels the selected paper with the area you judge right, `y` confirms its best area.
- **Reviews:** every review against the review rubric, the poor ones first (in yellow), with
  its share of the criteria met, its alerts and the criteria it misses; beside it, each criterion
  of the selected review with the deciding sentence, the rules that held and, when missed, the
  advice, then the review's text; `o` opens the review on OpenReview. Opening the tab lists every review at once: those not embedded yet are judged by the
  rules alone (their score marked `*`), and `k` embeds them (locally). `space` marks reviews and
  `c` comments on the marked ones (else the selected one): as a reply to each review that its
  reviewer reads, listing what it misses with a suggested action for each, the alerts first
  (`reviewers-poor-review`), or to each paper's SPC (`spc-poor-reviews`), reviewed and editable
  before you type `SEND`.
- **Rubrics:** the area rubrics, one YAML editor each, and the review rubric (`reviews`, last;
  saving it rescores the reviews and says which became poor, or stopped being). `ctrl+s` checks and saves your copy, then
  shows what the edit changed: how many of the area's topics are nearest to it when left out,
  and how many labelled papers get their label as best area, before and after, naming the
  papers it fixed and broke. `ctrl+r` drops unsaved edits; edits of other areas are kept while
  you switch between them.
- **Acceptance:** what the main track and Findings would take, two ways side by side: from the
  reviewers' ratings weighted by their confidence, against the cut-offs you type above the
  table (main track from `acceptance_main_min`, else Findings from `acceptance_findings_min` if
  the authors opted in), and from the meta-reviews' recommendations. Each paper's outcome both
  ways, best scored first; beside it, counts and rates out of the active papers (withdrawn and
  desk-rejected ones left out), the papers where the two ways differ, and how many papers score
  at least each cut-off, by half points. Arithmetic on your snapshot only: no decisions suggested.
  **Your preferences** (`main`, `weak main`, `findings`, `weak findings`, `reject`): the buttons
  above the table, or keys `1`-`5`, set one for the marked papers (`space`, `*`), else the
  selected one (`none`, `0`, removes it), as does the `prefer` command; kept in `preferences.json`. *note…* edits your
  note on them, why you prefer that outcome (empty removes it; kept in `notes.json`), as does
  `enter` on a row. The selected paper's whole note shows above the summary, the *Note* column
  shows its start (exports carry it whole), and it is the spreadsheet's *Main concern*. The
  *Yours* column
  shows them and the summary counts them (weak ones as their outcome). In the spreadsheet your
  preference sets the AC recommendation (main and weak main as Proceedings, Findings and weak
  Findings as Findings, reject as Reject), over the area and the rules below; a weak one, or one
  other than the SPC's, goes to *Borderline*. With a preference, the main concern is your note
  and the status *Resolved*; without, the concerns below and *To discuss*.
  Cut-offs take decimals (scores compare as shown, to two decimals: the default 5.67 takes
  ratings 5, 6, 6). `z` asks for a format. *The PCs' AC spreadsheet* writes
  `sheet-MAIN-FINDINGS.csv` in the data folder, one per pair of cut-offs: columns E-K of the PCs' AC spreadsheet, every paper by number, by fixed rules.
  Recommendations (SPC, AC): the meta-review's, else the reviewers' at the cut-offs (AC
  "Undecided" without ratings, never Findings when the authors opted out). Issue, first that
  holds: *Procedural issue* (missing meta-review or recommendation, Findings against the
  authors' choice), *Scientific disagreement* (`disagreement`, `meta_vs_ratings`), *Review
  quality* (short, recycled, generated-looking reviews, low confidence), *Borderline* (SPC and
  reviewers differ, or the paper is accepted although the PCs' relaxed rule, at most one 5 and
  all else 6 or more, rejects it). Main concern: every such message. Discussion: *Written
  clarification* for procedural or borderline cases (status *To discuss*), *Information only*
  for other issues; never *Meeting*, which is yours to pick. Status: *Resolved* with your
  preference, else *To discuss*; withdrawn and desk-rejected papers get their
  administrative status. Ignored issues are left out. Pick **your area** above the table
  (kept in `areas-view.json` across restarts; `acceptance_area`, e.g. `"GAAI"`, until you pick
  one): the table's *Best area* column shows each paper's (your label, else its best share),
  red when not yours, and the summary adds both ways' rates with those papers rejected. In the
  spreadsheet, papers better suited to another area, by your
  label or else by their best area in the Areas tab's scores (cached ones load when you open
  the tab), get Issue *Other*, AC *Reject*, and the reason (each area with a larger share
  than yours, and yours, in percent). They go to *Written clarification* only when something else would
  accept them (the SPC, your cut-offs, or the PCs' relaxed rule), and the concern says which.
  Papers without area scores or a label are left as they are: label the misplaced ones (`b`)
  to override the scores. The file is then `sheet-MAIN-FINDINGS-AREA.csv`.
  The **Agent** column counts "agent" and "agents" (also in "multi-agent", case ignored) in
  each paper's title, abstract and text, as `count (P %)`, P being its share of the highest
  count among the active papers; "—" while the PDF is not downloaded (Papers tab: `p`).
  **Pangram** columns show the PCs' generated-text verdicts (AI share in percent, prediction and confidence) for
  each paper's full text and abstract: put their CSV export of Pangram's results (columns
  `base_paper_id`, `document_type`, `prediction`, `confidence`, optionally `ai_percent`) in the data folder's `pangram/`
  (every CSV there loads at start and on `r`, later names win). Shown only, never in the
  spreadsheet nor the checks.
  The other format, *columns you pick*, writes `table-MAIN-FINDINGS[-AREA].csv`: the table's
  rows in its current order (sort by a header first), with the table's columns you keep, as
  shown, and any of *Title*, *Abstract*, *Authors* (empty while hidden from you), *Review
  history* (reviews, meta-reviews and official comments, oldest first, each with its date;
  signed by anonymous ids such as `Reviewer_aB3x`, anyone signing with a profile by role, never
  by name) and *Paper text* (as extracted from the PDF, page by page). These come from the
  cached records: empty for papers not synced yet, and the text for PDFs not downloaded
  (Papers tab: `p`); the notice counts both. Cells can be long: spreadsheet apps may cut a
  paper's text past 32,767 characters.

**Labels are how the scores get better.** A labelled paper joins its area's vectors (never
when it is itself scored), and every rubric edit is measured against the labels, so you can
see whether a new topic, exemplar or rule helps on your own papers. Labels live in
`labels.json`; the agreement with them is in every result's header.

The line above the tabs says where the process stands ("Reviewing: reviews due 13 Nov, in 25
days") and how old the snapshot is, in yellow once it is past `snapshot_stale_hours`.

Marks are per issue: actions apply to the papers of the **marked** issues, and to the selected
paper when nothing is marked. The SPCs tab is a tree: Enter expands an SPC into its papers and a
paper into its issues (with their check and when they were last emailed); marking an SPC or
paper row marks all its issues, and a templated email to SPCs lists, for each SPC, only the
issues marked under them. Comments and templated emails list
only the marked issues, so a paper can get a new comment about just its new issues. `space`
marks or unmarks, `*` marks everything the filter shows (or clears the marks if all are
marked), and `a` opens a menu of what can be done, naming the papers it will act on.
The footer shows the main keys of the tab you are in, and each key works only in the tabs it
makes sense in (marking in Papers and SPCs, scoring and labels in Areas, saving in Rubrics).
Each action also has its own key, listed in the menu and in the command palette (`ctrl+p`),
which likewise offers the current tab's actions:

| Key | Action |
|---|---|
| `f` | Filter by SPC, `#N`, issue text or color |
| `g` | Show or hide 🟢 papers |
| `n` | Show only the issues no comment or email listed yet (then `*` marks them), or all |
| `x` | Ignore the marked issues (else the selected one), or count them again if all are ignored |
| `space` / `*` | Mark or unmark the selected issue (or an SPC's or paper's issues; Reviews tab: review; Acceptance tab: paper) / everything shown |
| `+` | Mark the shown issues (Papers or SPCs tab) by color, sent status (never commented on, emailed, or either) and check, picking several options: any option within a group, every group chosen; `None` clears the marks |
| `a` | Action menu for the marked papers or SPCs, else the selected one |
| Enter, `d` | Paper details: metadata, every check with its outcome, each reviewer and what reached them, anonymous reviews |
| `o` | Open the selected paper on OpenReview, from any tab listing papers: Papers, SPCs, Areas, Acceptance (Reviews tab: the review) |
| `v` | Open the paper's PDF in your default viewer, downloading it first if needed |
| `w` | Open the paper's local data folder in Finder/Explorer |
| `p` | PDF: for one paper, a dialog with its path and text (`c` shows it in Finder/Explorer, `v` opens it, `y` copies the path); for marked papers, download the missing ones |
| `u` | Supplementary material: the same dialog, showing the zip's file tree |
| `i` | Run the document checks, downloading what is missing |
| `m` | Templated email to the SPCs (SPCs tab) or to the papers' people, reviewed and editable before you type `SEND` |
| `c` | Comment on each paper's forum with its issues, or with a comment template, choosing who else reads it (SPCs, reviewers, late reviewers; on one paper, each reviewer), reviewed and editable before you type `SEND` |
| `e` | Free-form email to reviewers, late reviewers or SPCs, reviewed and editable before you type `SEND` |
| `k` | Score the papers' areas, choosing what to embed (title, keywords, abstract, PDF text, reviews, meta-reviews), or, in the Reviews tab, the reviews against the review rubric; paper data only goes to local endpoints |
| `h` | Choose the areas the Areas tab shows (kept with the sort order in `areas-view.json`) |
| `b` / `y` | Label the selected paper's area: pick it (best first, with shares) / confirm its best area (Areas tab) |
| `ctrl+s` / `ctrl+r` | Save the edited rubric and show what it changed / drop the unsaved edits (Rubrics tab) |
| `z` | Export the Acceptance tab as CSV: the PCs' AC spreadsheet columns at the typed cut-offs, or the columns you pick, with title, abstract, authors, review history and paper text on offer |
| `1`-`5` / `0` | Set your preference (main, weak main, findings, weak findings, reject) for the marked papers, else the selected one / remove it (Acceptance tab) |
| `t` | Switch between the Papers, SPCs, History, Areas, Reviews, Rubrics and Acceptance tabs |
| `s` | Sync with OpenReview |
| `l` | Legend of all checks; type to filter them, Esc closes |
| `r` / `q` | Reload / quit |

Syncing, downloading, inspecting and sending run in the background behind a progress dialog,
and the rest of the interface waits meanwhile. The dialog keeps a live log of each step, of
every retry with the time it waits (and whether OpenReview asked for it), and of anything that
failed. Esc, or its Interrupt button, stops the job at the next paper, or right away during a
retry wait. Work already done stays: downloads and inspections are kept, while an interrupted
sync saves no snapshot. An expired session brings up a sign-in dialog. In the command line,
retries and waits are logged to the terminal, and `ctrl+c` interrupts.

### Ignoring issues

A flag you have checked and judged harmless can be ignored: `x` on its row (or on several marked rows), or `ignore N CODE`.
It stays in the list, in gray with ⚪, so nothing disappears silently, but it no longer makes the
paper red or yellow, doesn't count for its SPC, and is left out of every email and comment.
`report`, `issues` and the CSV mark it as ignored. It stays ignored across syncs for as long as
its check keeps flagging it; for review checks, that is per reviewer. `x` again, or `--undo`,
counts it again.

## Email

`email` (or `e`) writes through each paper's OpenReview message invitation, signed as that
paper's Senior Area Chairs. Messages can go to its reviewers, to its late reviewers (assigned,
no review yet), or to its SPCs. `{{fullname}}` in the body becomes each recipient's name. Before
anything is sent, you see every message in full, with whom it goes to and through which paper,
the same preview as for templates (with the same warnings about repeats and old snapshots), and
you confirm by typing `SEND`. OpenReview doesn't let SACs email authors.

### Templates

`outreach` (or `m`) composes one message per recipient from the current issues. Shipped
templates:

| Template | To | About |
|---|---|---|
| `spc-digest` | each SPC | every open issue on the papers they supervise |
| `spc-late` | each SPC with pending SPC work | meta-reviews, recommendations, stalled discussions, unacknowledged rebuttals, silence |
| `spc-deadline` | each SPC still owing meta-reviews | the meta-review deadline |
| `spc-late-reviews` | each SPC with missing or late reviews | reminding the reviewers is their job |
| `reviewers-late` | each paper's late reviewers | their missing or behind-schedule review |
| `reviewers-deadline` | each paper's late reviewers | the review deadline |

SPCs get one message each, listing all their papers, sent through the message invitation of one
of those papers: OpenReview lets SACs write only through a paper's invitation, and any of an
SPC's papers reaches them. In SPC messages and forum comments each issue carries its color (🔴, 🟡), what
its check verifies and a suggested action, one per check, from
[`resources/spc_actions.txt`](aamas_review_monitor/resources/spc_actions.txt) (edit it to change
the wording). From `reviews_urgent_days` (7) before the review deadline on, the actions on
missing and late reviews turn urgent: press the reviewers, and start looking for emergency
reviewers. A comment too long for OpenReview drops the actions first, then the
explanations. Reviewers get one message per paper. Templates are plain files in
[`aamas_review_monitor/resources/templates/`](aamas_review_monitor/resources/templates/):

- **Header:** `Name:`, `Description:`, `Audience:` (`spcs`, `late-reviewers` or `emergency-reviewers`), `Codes:` (the
  issue codes it covers, or `*` for all) and `Subject:`.
- **Body:** after a `---` line. Placeholders are `$issues` (in SPC messages and comments, each
  paper's first issue from a check is followed by that check's legend entry, so the reader
  knows what it verifies), `$papers`, `$count`, and per paper
  `$paper`/`$url`, plus `$deadline_reviews`, `$deadline_reviews_emergency`,
  `$deadline_reviews_spc`, `$deadline_meta_reviews`, `$deadline_acknowledgements` and the
  `$days_...` left for each, `$discussion_start` and `$reviews_min`. OpenReview fills in
  `{{fullname}}`.

Edit them, or add your own next to them. In the terminal UI, the picker suggests (and
highlights) the SPC template about the fewest codes that covers every chosen issue: with only
missing or late reviews selected, `spc-late-reviews`.

### Comments and history

`comment` (or `c`) posts an Official_Comment on each paper's forum, signed as its Senior Area
Chairs. Program Chairs and SACs can always read it, and you choose who else can, as on
OpenReview: the SPCs, all reviewers, the reviewers who submitted, each paper's late reviewers
(their anonymous `Reviewer_xxxx` groups) or, when commenting on a single paper, any of its
reviewers. By default the text comes from
[`resources/comment.txt`](aamas_review_monitor/resources/comment.txt) with the paper's open issues,
and you can edit each comment before posting. A paper whose issues are all missing or late
reviews gets [`resources/comment-late-reviews.txt`](aamas_review_monitor/resources/comment-late-reviews.txt)
instead (its `Codes:` header says which), reminding the SPC that chasing reviewers is up to them:
let SPCs read it, or it reaches no one who can act.

Instead, you can pick a comment template from
[`resources/comments/`](aamas_review_monitor/resources/comments): it goes only to the papers with
an open issue among its `Codes:`, readable by its `Readers:` unless you change them, titled by
its `Title:`, and takes the email templates' placeholders. `reviewers-late` tells each paper's
late reviewers that their review is due; `reviewers-overdue` tells them, past the deadline, that
it is overdue and asks them to confirm whether, and by when, they can submit it;
`reviewers-scores` asks all reviewers of a paper whose ratings diverge to read each other's
reviews and reconsider their scores; `reviewers-discussion` asks the reviewers and the SPC of a
paper with a quiet discussion to start it; `reviewers-disagreement` asks the reviewers and the
SPC of a paper whose ratings diverge, with no reviewer comment yet, to discuss their differences; `reviewers-acknowledgement` reminds all reviewers of a
paper with acknowledgements missing of the mandatory post-rebuttal acknowledgement. A paper with no nameable late reviewer is skipped. Add your own next to them. The two about poor reviews
(`Codes: poor_review`) are offered in the Reviews tab, and `comment --template` judges the
reviews for them (cached embeddings, else the rules alone); the `review-authors` reader posts one comment per review, replying to it.

Every email and comment the app sends, or fails to send, is appended to
`~/.aamas-review-monitor/history.jsonl`. It records when, through which paper, about which
papers, to whom, the subject and body, and the template used. `history` and the History tab show
it, and paper details and the SPCs tab show the part about each paper or SPC. Paper details
also list each anonymous reviewer (review in or not, emergency, assigned when) with every comment
and email that reached them, and the Reviews tab shows when you last commented on each review
(`Commented`) and, for the selected review, those comments and anything else that reached its
reviewer (reminders, comments to all reviewers). Comments are
never retried automatically, so a comment can't be posted twice.

Nothing goes out unreviewed, and everything can be edited first. In the terminal UI, the
review dialog lists every message or comment (⚠ marks repeats), with the selected one's
subject (or title) and text editable beside it; typing `SEND` sends them all as edited. A box
above them holds the template's subject (or title) with its placeholders, such as `$paper` or
`$deadline_reviews`, listed below it with their meaning and value: Enter there fills it in for
every message or comment at once. Comment titles take the same placeholders. In the
command line, `--edit` opens each one in `$VISUAL` or `$EDITOR` before the preview (the first
line holds the subject); the draft file stays in the private data folder and is removed
afterwards. Empty texts, and comments longer than OpenReview allows, are refused. The history
records what was actually sent, edits included.

Every preview also checks the history. It flags each email whose recipients already got the
same template (or, for free-form emails, the same subject), and each paper that already has a
comment from the app. It also says how old the snapshot behind it is, with a warning once it is
older than `snapshot_stale_hours` (12 by default), because a reminder based on old data may
chase work that is already done. Warnings don't block sending: you still decide when you type
`SEND`.

## Configuration

Defaults are in
[`aamas_review_monitor/resources/config.json`](aamas_review_monitor/resources/config.json): the
venue, OpenReview field names, the AAMAS 2027 dates, every threshold, and the retry policy.
Override any of them in `~/.aamas-review-monitor/config.json`, for example
`{"reviews_words_min": 200, "deadline_meta_reviews": "2026-12-10"}`. Overrides are checked at
startup: a misspelt setting, a value of the wrong type or a malformed date stops the app with
the reason, instead of being quietly ignored. Use `AAMAS_MONITOR_DATA` to keep the data folder
elsewhere.

## Data and confidentiality

- Snapshots keep only process metadata: assignments, ratings, word counts, comment dates,
  MinHash fingerprints of reviews (comparable, but the text can't be recovered from them), and
  which entries of the marker lists a review matches.
- Paper content, reviews, PDFs, extracted text and document check results are cached in
  `~/.aamas-review-monitor/papers/`, what the app sent in `history.jsonl` next to it, the issues you ignore in `ignored.json`, your copies of the area rubrics in `rubrics/` and of the review rubric in `review-rubric.yaml`, your
  area labels in `labels.json`, your acceptance preferences and notes in `preferences.json` and `notes.json`, the PCs' Pangram results in `pangram/`, and the embeddings (with the text embedded) in `cache/embeddings/`.
- **Run it in your own terminal, not through an AI coding assistant.** Its output and its cache
  hold submissions, reviews and the identities of reviewers and SPCs.
- The project is developed and tested only on synthetic data. The screenshots above are
  synthetic too.

## Development

```bash
uv sync                    # environment and development tools
uv run poe test            # tests (synthetic data, no network)
uv run poe static-checks   # compile, ruff format/lint, mypy
uv run poe install-hooks   # optional local Git hooks
uv run poe rubrics-benchmark [--split dev|test] [--rubrics DIR] [--model M]
uv run poe reviews-benchmark [--split dev|test] [--rubric FILE] [--model M] [--abstract-min X]
```

`rubrics-benchmark` measures the area rubrics on 318 published AAMAS 2026 papers, labelled in
`scripts/aamas2026_areas.json`: it downloads the public proceedings once (to
`~/.cache/aamas-rubrics-benchmark`), scores titles, keywords and abstracts as the app does
(rules on the PDFs too) with a local embedding endpoint, and prints how often the best area is
the label, overall, per channel and per area. Tune rubrics on `dev`, report `test`; `--rubrics`
takes a folder of rubric copies that replace the shipped ones. On the test split, the shipped
rubrics get 76% with either `nomic-embed-text` (the default) or `bge-m3`, whose embeddings
alone do worse (65% against 69%).

`reviews-benchmark` measures the review rubric on 238 public ICLR 2017 reviews from
[PeerRead](https://github.com/allenai/PeerRead) (OpenReview's API now wants a browser check for
anonymous reads), downloaded once to `~/.cache/aamas-reviews-benchmark`, against hand labels for
60 of them in `scripts/iclr2017_review_labels.json` (two independent annotators, 97% agreement;
only agreed labels kept). Margins and rules were tuned on `dev`; on `test` (115 reviews,
`nomic-embed-text`), 10% of reviews come out poor and the criteria agree with the labels 87-100% of
the time, except actionable, justified and novelty (72-75%) and strengths (63%: the labels ask for
specific strengths, the alert only for any). Each paper's reviews are also checked against
another paper's abstract: at `reviews_abstract_min` 0.6, 95% of reviews match their own paper and
63% of the swapped ones are flagged.

Commits follow [Conventional Commits](https://www.conventionalcommits.org/), from which
semantic-release derives versions. Releases are GitHub releases only: the wheel and sdist are
attached to each release and kept as workflow artifacts, and nothing is published to PyPI.
Contributor and agent notes, including how to add a check, are in [`AGENTS.md`](AGENTS.md).

## License

See [LICENSE](LICENSE).
