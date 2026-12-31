<!-- Shared rules. codex reads docs from the git root (site/) down to cwd only,
     so report/CLAUDE.md is NOT loaded inside site/. Size: rule 4 (no byte budget).
     Gate: scripts/common/tests/test_agent_docs.py -->

## Getting started (where to work, what to run)

- **Work from `site/`.** The project root (`/Users/daeyoung/Desktop/AI/report`) is not a git repo. Every path and command below is relative to `site/`; run `git`, `gh`, and all scripts after `cd site`.
- **Tests**: `cd site && python3 -m pytest scripts` — the whole tree, no `--ignore`. **Must run from `site/`**: from the project root it fails collection (`ModuleNotFoundError: scripts`) and ends with "N collected, 6 errors", and **the count alone looks like a pass, so read the `Interrupted` line.**
- **Publish gates run in order** — each routine document holds the exact sequence; do not generalise one routine's order to another. US daily: `scripts/fill_numbers.py` → `scripts/apply_readability.py` (typography override — before any check) → `scripts/apply_colors.py` (US sign colours) → `scripts/run_gates.py check`. KR daily: the same without `apply_colors.py`. `run_gates.py` reads its per-market gate list from `config/prepub_gates.json` (`us`, `kr`, `us-news`). US news runs its own checkers (`.claude/ORCHESTRATOR.md` STEP 3.5) and writes the record with `run_gates.py record --market us-news`. Weekly (`check_period.py`, US weekly adds `--insight`), Japan weekly (`check_japan.py`), Japan daily (`check_japan_daily.py`, via its wrapper) and thesis (`check_thesis.py`) run their own gates as listed in their orchestrators. Note `check_style.py` takes a path only — it does not accept `--html`.
- **Hand-edited posts**: `python3 scripts/verify_post.py posts/DATE.html` (compares the number multiset against git HEAD).
- **Trigger data collection manually**: `gh workflow run collect-market-data.yml -f force=true` (same for `collect-kr-data.yml`, `collect-thesis-data.yml`).
- **Check unreviewed posts**: `python3 scripts/review_gate.py pending --hook`. The SessionStart hook calls this automatically, but the hook ends in `|| true` and fails silently — run it by hand whenever the queue looks wrong. The 「조판만 바뀐 N건」 and 「판정 불가」 queues have their own handling — `.claude/REVIEW_GATE.md`. The hourly launchd runner (`review_gate.py run --correct`) reviews us/kr daily, weekly and Japan posts with Codex (`scripts/review/kinds.py`), then — for us/kr daily only — invokes Claude to verify, correct and republish from an isolated clone. Drafts in `reviews/pending/` alone never authorize `mark`; follow `.claude/REVIEW_GATE.md`.

## Adding something new — keep this shape

Before you write new guidance, **decide where it goes.** `scripts/common/tests/test_agent_docs.py` enforces the shape.

| What you are writing | Where it goes |
|---|---|
| Rules, commands, gate order that apply to every task | **this file** |
| One pipeline's module map, I/O, invariants, gate markers, operational traps | `scripts/<p>/CLAUDE.md` |
| Design rationale, history, user quotes, bypasses that were found | `docs/superpowers/specs/` |
| Report authoring spec / routine procedure | `.claude/agents/*.md` / `.claude/*_ORCHESTRATOR.md` |
| A step-by-step procedure with a clear trigger | `.claude/skills/<name>/SKILL.md` |

1. A leaf holds **only the contract you need while working** — send history to a spec and end the section with **"When changing this: read `<spec>` before touching `X.py`."** A bare pointer does not get read; it has to be a conditional instruction. Name the **spec file**, not the directory. A path that no longer exists goes in **strikethrough** (`~~scripts/gone.py~~`) — that is the only exemption the reference gate honours.
2. New pipeline → create the leaf plus the `AGENTS.md → CLAUDE.md` symlink, and add its name to `LEAVES` in the test.
3. **No copies.** `AGENTS.md` is always a symlink (`site/` alone runs the other way).
4. **No byte budget (2026-12-06 user: "no 32 KB limit").** codex reads instruction chains whole up to 1 MiB because `project_doc_max_bytes = 1048576` is set in `~/.codex-pinned/bin/codex` and `~/.codex/config.toml`; never set it to 0 — that turns instruction files off. Size is no longer the reason to move text: rule 1 (contract here, history in a spec) still decides what goes where.
5. English is fine for CLAUDE.md / AGENTS.md / SKILL.md (2026-09-05); keep Korean where the Korean string *is* the data (section labels, controlled vocabulary, gate markers).

## Pipeline index — which file to open when

`scripts/{us,kr,thesis,japan,fund,ja,verification}/CLAUDE.md` attaches **automatically** when you touch a file in that directory. Everything below must be **opened explicitly**.

| Pipeline | To change the routine | Report spec |
|---|---|---|
| US morning brief | `.claude/ORCHESTRATOR.md` | `.claude/agents/brief-report-writer.md`, `brief-data-collector.md` |
| KR close brief | `.claude/KR_ORCHESTRATOR.md` | `.claude/agents/kr-report-writer.md` |
| Ticker thesis watch | `.claude/THESIS_ORCHESTRATOR.md` | pages are never hand-written — `scripts/thesis/content.py` |
| Weekly | `.claude/WEEKLY_ORCHESTRATOR.md` | `.claude/agents/period-report-writer.md` |
| Japan weekly | `.claude/JAPAN_ORCHESTRATOR.md` | `.claude/agents/japan-report-writer.md` |
| Japan daily | `.claude/JAPAN_DAILY_ORCHESTRATOR.md` | `.claude/agents/japan-daily-writer.md` |
| Japanese edition translations (US daily, US news, Japan daily) | `scripts/ja/CLAUDE.md` | `scripts/ja/translate.py`, `scripts/ja/review.py` |
| Post-publish review | skill `review-gate` (`.claude/REVIEW_GATE.md`) | ledger `reviews/index.json` |


## Rules

Rationale and history live in the documents each rule points to. Only the rule itself belongs here.

1. **Design**: Toss system (Toss Blue #0064FF, Pretendard, 14px rounded cards, flat).
2. **Pagination**: `break-inside: avoid-page` per section.
3. **Fact-check gate**: never publish `[확인필요]`. Resolve an unverified item by research or delete it. **Never invent a number — deleting beats inventing.**
4. **Banned term "buy-side"**: never use buy-side / buy side / 바이사이드 anywhere in US or KR posts. Judgment header 「시장 판단 및 전략」, boxes 「전략 해석」. `BANNED_LABELS` in `scripts/us/macro_gate.py` scans the whole post.
5. **Voice** (Korean prose): **numbers, facts and sources are strict; sentence, structure and rhythm are the writer's call**. Clarify actors, active voice, one topic per paragraph, conclusion first per section. No body indent; `word-break: keep-all`. `COMMON` terms stay, `PLAIN` transliterations get spelled out, no gloss for what a PM knows (lists in `scripts/us/style.py`). **US/KR (daily, weekly) are desk documents for a PM** declared by `<body data-register="da">`. `scripts/check_style.py` **blocks only** a non-`-다` register, workflow words (원장·회차·판정불가, filenames, code) even in captions, and 「국채 급등·급락·폭등·폭락」. Other style findings and `check_readability.py` notes are re-read hints that never block, even with `--strict`. Calculations go inside `<details data-provenance>`. Details: `.claude/agents/STYLE_EXEMPLARS.md`.
   **STEP 2.5 "remove the AI tell" is gone from every routine (2026-10-01).** The local runner's post-publish codex style share is findings only since 2026-11-06 (`review_gate.STYLE_REWRITE`; old rewrite path `scripts/review/style_pass.py`, kinds `scripts/review/kinds.py`), so the published text is the draft that passed the **pre-publish codex review** (`.claude/PREPUB_REVIEW.md` — accuracy fixes in every post that runs the review; translationese/term findings are edited only in US daily, and only edits that pass the STYLE_CLOSE guard and meaning check land (§3); KR daily, Japan daily and the weeklies record them without fixing (§7-1, §8, §9); the news posts are reviewed for accuracy only (§6, §7-2)) plus STEP 2.6 style close when it is on (`.claude/STYLE_CLOSE.md`, off by default); writers' last edit is a translationese self-check (`scripts/scan_translationese.py`).
   When writing, editing, or translating prose for publication, including direct edits by the orchestrator, follow the writing review in `.claude/DESK_REPORT.md`.
6. **Center of gravity: market/price coverage > judgment/positioning.** Price sections carry `<p data-standing>` in their first two paragraphs, and only assets whose `moves.band` is `큼` or `매우 큼` get a `<p data-cause>` digging into why. Do not fix the order — lead with whatever there is something to say about that day. **US only**, so the body lives in `scripts/us/CLAUDE.md`; logic `scripts/us/weight.py`; design `docs/superpowers/specs/2026-08-30-recap-weight-rebalance-design.md`.
7. **Intraday**: only turning points that change the reading (STYLE_EXEMPLARS §11).
8. **Browser choice**: Prefer Obscura locally and on GitHub Actions. Use its MCP server or `obscura fetch` for public pages only when the job allows network access. Keep Chrome for an existing login, searchable PDFs, explicit Chrome requests and compatibility checks. Fonts are Pretendard / Apple SD Gothic Neo. **Foreground `sleep` is blocked — use `/bin/sleep`.** Playwright is installed.
9. **Verification**:
   ⓪ **A `<div>` still open at `</section>` closes the body container there** — later sections lose the 1120px cap and the side margins, and balanced open/close counts across the document do not rule it out. `readability.section_div_breaks()`, run by `check_readability.py` before both US and KR publishing.
   ① Check responsiveness with Playwright: `scrollWidth == viewport width` at 390 and 1280. **Never eyeball a screenshot.** Use `scripts/common/report_browser.py` for Playwright. It tries Obscura first and falls back to Chromium if Obscura is missing or cannot start or connect. Keep Chromium-specific rendering tests on `chromium_browser`. In restricted macOS writing and review sessions, leave browser checks to the publisher in a regular terminal.
   ② When editing body text, compare the **data-token multiset (numbers, %, tickers) before and after** to guarantee the figures did not move.
   ③ Body container and nav bar are 1120px; wrap tables in `.tbl-scroll`.
   ④ Base is 42em/16px; **at 1024px and above it is 17px with no width cap.** Do not remove `word-break: keep-all`. Put the body `font-size` **on bare `p` only** — putting it on `.card p` outbids `.caption` and renders 12.5px captions at body size. `scripts/apply_readability.py` (v4) applies and repairs this automatically.
10. **Scheduled runs arrive late**: since 2026-08-27 the Actions scheduler delays scheduled runs by 2–5 hours. **Moving the cron time is not a fix.**
    ① All four collectors (market, KR, thesis, weekly snapshot) commit and push through **`bash scripts/ci/push_with_retry.sh`** (if the exec bit lands as 100644 in the index they all die with `Permission denied`). **A staged-only change does not survive this** — `git rm --cached` without a commit is undone by the next `pull --rebase --autostash`. Commit anything you want to keep. **Retry only on a rejected push** — a conflict or an auth failure dies in the same place, and a conflict leaves `.git/rebase-merge` behind that kills the remaining attempts too.
    ② **When the routine wakes before collection**, STEP 0 runs `gh workflow run <wf> -f force=true` directly, then **captures the run ID and waits with `gh run watch "$RUN" --exit-status`** (a bare `gh run watch` waits on the wrong run, and without `--exit-status` a failed collection reads as success). Afterwards re-read `report_date` and `complete`, and **do not publish if the data is still early.** Put the idempotency guard **after** collection, or — if it runs first (US/KR STEP 0-1) — stop only when `report_date` equals the expected session; a bare guard first makes the routine read yesterday's data and quit with "already published".

## Lessons that apply everywhere (moved from local notes, 2026-12-06)

- **When designing a new section or data source, let code write the computable facts and the writer only interpret** (design principle since 2026-11-19 — implemented so far in Japan daily v2; US/KR writers still write direction sentences under their own contracts, so this does not change an existing writer). Code prints direction, spread and change sentences in a fixed form (e.g. 「10~30년 금리 스프레드가 전 거래일 대비 2.5bp 확대됐다.」) and the writer may not restate or flip them; new data carries `field_id`·`observation_date`·`value`·`unit`·`source_id` and a state `current` · `stale` · `invalid`, and same-day change sentences use `current` only. Do not police free prose afterwards with regexes — when a design review keeps returning the same kind of finding, remove the place where the writer types that fact. When changing this: read `docs/superpowers/specs/2026-11-19-japan-daily-v2-accuracy.md`.
- **Odd published prose → suspect the formatter or gate first.** Find the code that produces that shape, then feed it the largest thing the writing contract allows and check the tool keeps it; fixing only the contract gets undone by the tool next run. Also look for metrics a gate computes but never uses.
- **Cloud routines cannot reach finance hosts** (Yahoo, MOF, CFTC, FRED — connection fails). Data is fetched by Actions and routines read committed files. Before adding a network step to a routine or moving a pipeline onto one, `curl` that host from a throwaway one-off routine first.

## Work routine — 7 steps per command (user instruction, 2026-09-04)

**Local development roles (2026-12-06): Codex designs, implements and fixes. Claude independently reviews through a read-only session.** In a Claude chat, return findings to the Codex implementer. Use these assignments for development wherever older local notes name the opposite roles. Operational report roles follow each pipeline’s instructions until that pipeline has passed its private trial and been switched.

**Triage first — "who notices if this is wrong?"** Light (typo, wording, lookup): just do it. Normal (existing-module behaviour change, reproduced bug): steps 4–6. Heavy (new judgment logic, gates, data contracts, published figures, costly to undo): all 7. Constant or model-ID swaps: TDD + full tests. Unsure → heavy.

1. **Design** — write the spec. Keep it out of `site/` until it has passed review; it lives in the task's `../plans/` file (step 3), and the lasting rationale goes to `docs/superpowers/specs/` once settled.
2. **Design review** — have Claude review the brief and checkout before implementing. From the checkout, run `python3 scripts/ci/claude_review.py --out <result> < <brief>`. Supply the scope, acceptance criteria and known failure cases in the brief.
3. **Update the task's file in `../plans/`** (one per task, index `../plan.md`; outside `site/` to stay out of publish commits). Record each point of feedback as **accepted / rejected / partially accepted in a table** — rejected ones with the reason.
4. **Implement** — TDD is the default here.
5. **Implementation review** — send the checkout and exact diff to the same read-only Claude command. Include the tests and their observed results. This is the development pre-commit review.
6. **Narrow fix** — Codex checks each Claude finding against the evidence, then fixes accepted findings in place.
7. **Broad fix** — when it touches gates, data contracts, or pipeline boundaries, **restructure the findings into a written fix plan** and work through it in stages.

The two review points are a local development rule. Scope repeated reviews to the same task and stage, and cap each stage at five reviews. If the same problem fails twice, bring the reproducer and remaining findings to the next Claude review. Codex remains responsible for changes and verification.

**Routine-published posts get a post-hoc gate**: when the SessionStart hook reports pending items via `scripts/review_gate.py pending --hook`, report it and follow the `review-gate` skill (`.claude/REVIEW_GATE.md`). Ledger: `reviews/index.json`.
