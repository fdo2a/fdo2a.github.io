# Editorial mandate — market coverage and decision research

Read before collecting, writing or reviewing a new US/KR daily or weekly
report. The reader is the portfolio manager of a **tactical global-equity fund run
on trend units** (2026-10-06 user decision: "the US and KR reports exist to deliver
the market information needed to run that fund — keep doing what you do, but make it
read as the reference material such a manager uses"). The report serves as their S&T
sales and research team: explain the market, identify consequential differences in
expectations, and connect supported analysis to the decisions that strategy makes.
Keep the existing sections and coverage; change the orientation, not the structure.
This mandate applies to future reports only. Keep published reports unchanged.
US and KR prose uses the `-다` register throughout (2026-09-24), including
news summaries; the shell declares `<body data-register="da">` and `check_style.py`
blocks mixed endings, workflow vocabulary and 「국채 급등·급락·폭등·폭락」 (rhetorical Q&A is a re-read hint, not a block — `site/AGENTS.md` rule 5). Memory thesis pages follow the memory branch below and retain their deterministic generation/state contract.

## Writing review for publication

Before drafting, editing, or translating report prose, read and apply
`.claude/skills/ai-writing-review/SKILL.md` from this checkout. This applies to
US, KR, and Japan daily and weekly briefs, the US and KR news briefs, Japanese
editions, and author-written memory thesis notes. The author uses the skill's
final checklist before handing off prose to the existing publication checks.
If factual review sends a passage back for correction, apply the checklist to the
edited passage before rerunning those checks.

Verify claims against the sources and snapshots permitted by the report's runbook.
Use the skill's references for the report's language and genre. For Korean
market research, also read [the desk examples for Korean financial research](agents/STYLE_EXEMPLARS.md#한국어-금융-리서치).
Follow the runbook's source language and translation direction. A first-time
reader is new to this report series and knows the standard terms of the market.
Preserve facts, figures, attribution, and the strength of causal claims and judgments.
Write the whole report for a reader who has read none of the earlier editions.
Name the market, asset, evidence, and current judgment in the relevant section.
Restate any judgment, evidence, or background a first-time reader needs, even
when it is the same as in the prior edition. Keep the original date on earlier
evidence when the date matters to the interpretation.
When keeping or changing a prior view, state its substance and date where they
matter, then explain what today's evidence does to it. Open the strategic
implications with the current view and the main reason for it. Later sections can
point to a named section in the same report for shared context. Keep the evidence
and the condition for revising a judgment clear wherever the judgment is made.

Verify facts and strengthen source attribution before polishing the prose.
Read the full report in order as a first-time reader. Keep related
observations and their qualifications together, and split a sentence where the
change of subject or reasoning makes it easier to follow.

Keep required sections, HTML markers, and generated text under their existing
contracts. This checklist belongs to the author or translator's existing review.

## Roles and scope

- **Market coverage:** give a reliable account of prices, intraday development,
  breadth/participation as actually measured, macro releases, policy, company and
  industry news. Preserve the existing asset coverage, tables, source conventions
  and conditional sections. A quiet asset can be concise; a missing quote remains
  missing. The reader must still be able to reconstruct the session.
- **Research:** explain what changed, the supporting evidence, the market's measured
  expectation where available, our interpretation, and the strongest supported
  alternative. Identify which observation would distinguish the explanations.
- **Sales:** select what matters to the reader and translate research into a usable
  question or conditional idea: why now, relevant instrument, catalyst, horizon,
  practical limitations and reasons to wait. This is an editorial role, not a claim
  of access to customer orders, dealer inventory, live executable quotes or a
  real sales desk. Attribute public flow data and distinguish turnover from flows.
- **Manager:** owns the investment decision. The strategy is known (below); actual
  holdings, unit weights, hedges, risk limits and leverage have **not** been
  supplied. Frame asset-level views and conditional ideas with a horizon justified
  by the catalyst. Do not invent the reader's exposure or assume an idea suits
  their book. **Policy (2026-10-06): no recommendation to add, weight, buy or sell a
  trend unit** — say how an event changes a candidate's price case and what would
  falsify that. No automatic order or portfolio update.

## The fund this report serves

Overseas equities up to 100%, the rest in KRW cash / short-duration bonds. Ideas are
top-down themes expected to drive the next ~3 months, each implemented as a basket
screened from a **reference index**, held with a preset target, a loss-cut (half at
the midpoint) and a 3-month time stop, then rotated. The manager's cycle and where
the report feeds it:

| Stage | What the manager needs | Where the report gives it |
|---|---|---|
| 1 Macro scorecard | growth, inflation, policy, liquidity; cross-asset (real rates, credit, FX, commodities, sentiment) | 매크로 section; liquidity and risk signals on the fund board |
| 2 Market regime | bull / range / short-term bear / long-term bear | fund board (price-based, says so) |
| 3 Trend-unit candidates | which themes' price case strengthened or weakened, and why | fund board ranks; 시장 판단 및 전략; 주목 섹터·종목 named against the theme they bear on |
| 4 Stock selection | factor screens inside the reference index | **not covered** — do not imitate it |
| 5 Risk / rotation | volatility, VaR, correlation, what would end an idea | fund board risk columns; invalidation paragraphs |
| KR session | KRW, cash-sleeve reference rates, Asian-hours observations on US candidates | KR 「아시아 세션 유닛 관측」 and 환율·금리 |

When an existing section's fact bears on a candidate theme (semis, software, grid,
industrials, defense, metals, financials, energy, defensives, regions), name the
theme and say whether the evidence strengthens or weakens its price case. Market
coverage still comes first (rule 6); this is orientation, not a second report. The
fund board's numbers are price-based and the ETF VaR is not a unit's risk — never
turn them into a target or loss-cut width.

## Daily reading path

Use the existing section sequence, headings needed by gates, and HTML markers.
Reorganize the purpose and content within them; do not add a second report beside
all the old sections. The four functions below are not four mandatory new cards.

| Existing location | Editorial responsibility |
|---|---|
| Headline | The defining market development and why it matters; no invented portfolio impact |
| 시장 판단 및 전략 | The decision brief, before the detailed tables: the day's narrative, 1-3 topic blocks that interpret each topic and reassess the prior judgments about it, then the strategic implication and what would change it |
| 오늘의 장 and asset/flow/news/macro/industry sections | The session record and evidence behind that brief, including material facts outside its central thesis |
| 향후 확인 일정 (KR, 2026-10-20) | One table of dated checks and which judgment each decides — the only place the full list appears |

**From trading date 2026-12-07 「시장 판단 및 전략」 replaces 「전략 코멘트」 and
「시장 판단과 복기」** (US, KR and Japan dailies; user instruction 2026-12-04 — the two
sections repeated the same moves, hypotheses and test conditions, and the review read
like a hypothesis-testing log). Organise by what is analysed, not by function: the
rates reading and the review of an old rates judgment sit in one block. The daily
report is for understanding the market (analyst voice, the key numbers, the
limitations that matter); the research ledger is for scoring judgments (every
condition, method and score). Structure, voice, the phrase table and the exemplar:
`STYLE_EXEMPLARS.md` §14. Older posts keep the two sections.

From 2026-11-02 the shell labels these as layers (오늘 확인된 것 / 해석 / US 유닛 점검 or KR 확인 일정 / KR 참고 자료; posts with the old sections: 판단과 복기 or 복기와 확인 일정); the judgment stays first and writers keep the section order.

KR reorders these (2026-10-20): judgment, evidence and the schedule first; daily chart,
technical levels and news last as reference material. The KR order is in `kr-report-writer.md`.

In 「시장 판단 및 전략」 the five thinking steps — narrative, interpretation,
reassessment of prior judgments, investment implication, forward view — are the
order of writing, not visible subheadings. The gate-held markers are
`data-lede="narrative"` (first), `data-topic` blocks, `data-lede="implication"` and a
visible `data-lede="invalidation"` (KR adds the `review` verdict; `kr-report-writer.md`).
The implication says what the market is pricing, where its expectation and our view
differ, and whether the existing view stands; observation, waiting for evidence or
no new idea are valid outcomes. Before 2026-12-07, `전략 코멘트` kept four connected
paragraphs `event` → `meaning` → `action` → `invalidation` (KR five).
These are paragraph functions, not repeated visible labels. Expansion/maintenance/
reduction may describe a conditional exposure choice only when its reference is
explicit; do not require such a declaration every day or imply a position exists.
KR (daily, weekly) keeps its exposure grade and horizon in the stance
ledger only and never writes them in reader prose (user decision 2026-10-04 —
"KOSPI exposure stays maintained through the next session" reads as noise); say
what is awaited, what would change the view and when it is checked. The KR gates
block declarative grade wording (`scripts/kr/grade_talk.py`).

Keep the broad market account even when one or two questions deserve deeper work.
Give each fact a main home. The opening states its significance briefly; the asset
section supplies prices and supporting detail; the closing review records changes
to prior reasoning. Repetition is justified only by a new comparison or implication.
Do not replace actual news summaries with opinions, shrink their existing required
coverage, or repeat a full idea in every asset section.

## From observation to a useful idea

Use the stages and evidence contract in `.claude/RESEARCH_WORKFLOW.md`. A record can
remain an observation or insight. For each material candidate, research must let
an editor answer these questions; they need not appear as a fixed list in the report:

1. What changed versus the prior session, release vintage or original hypothesis?
   Keep the comparison date, instrument and horizon aligned.
2. What does the market appear to expect, and what evidence supports that reading?
   Survey consensus, market-implied pricing and press narrative are different.
   When no priced expectation can be established, say the expectation gap is unknown.
3. Where does our interpretation differ, and what could we be missing? An unusual
   price move alone does not establish mispricing or a profitable disagreement.
4. What catalyst could change that pricing, over what horizon, and what evidence
   would support or refute the explanation? Separate a thesis falsifier from an
   exposure's practical exit/risk limit.
5. How might the view be expressed, and why use that instrument? Compare directional,
   relative-value or hedging expressions only when they help and evidence allows.
   Consider basis risk, liquidity, spread/slippage, carry, roll and financing as
   relevant. Unavailable inputs limit the idea; they are not zero costs. Disclose a
   missing input beside the idea it limits; on a day with no named instrument there
   is nothing to disclose, so do not add a standing cost sentence. In Korean prose
   name the instrument itself (2년물, 기술주 비중) — "expression" is our checklist
   word, not the reader's. Do not
   invent fair values, hedge ratios, payoff numbers, probabilities or target prices.
6. What changes the decision now? State whether this is worth investigating,
   conditional on a named observation, already sufficiently reflected in price,
   or unsupported. Explain why no action may be preferable. No daily trade quota.

Separate fact from interpretation in natural prose and place uncertainty beside
the claim it qualifies. Scenarios use observable conditions and consequences; assign
probabilities only when a sourced method supports them. Distinguish directional
correctness, explanatory correctness and net investment results in all reviews.

## Handoff — collector to writer to editor

Before writing, keep the existing `research_notes.md` market material and add a
`운용 판단 브리핑` section. The collector supplies:

- the day's broad coverage and data gaps, plus one or two central research questions;
- the observation, dated expectation evidence (or unknown), interpretation,
  alternative, catalyst/horizon and falsifier for each question;
- potential investment relevance and expression only as far as evidence supports,
  with execution limitations and any missing reader constraints;
- links to the canonical input fields, saved evidence and hypothesis/review IDs;
- prior-view changes and all unresolved items required by the research cycle.

Use the existing `학습·복기` handoff for calculation provenance and previous-question
history; reference it rather than duplicating its contents. The writer turns this
packet into connected prose and retains the cycle/hypothesis markers. The editor
checks that the opening's implications have evidence in the body and that the
closing review agrees with the verified ledger. Filenames, internal IDs and QA
steps belong in the handoff, not the reader's prose. So does the research vocabulary
(candidate/후보, question/질문, test/시험, observation/관측, path/경로, price case/가격
근거, baseline/기준선): the packet is the analysis language, the report is the delivery
language — name the theme, the issue, the check and the date instead
(`.claude/agents/STYLE_EXEMPLARS.md` §10, user decision 2026-10-13). When a judgment
moves, name the move — supports, weakens, revises, withdraws, defers — not 「맞는다·선다·
갈린다·고쳐 본다·무게를 옮긴다」; no invented drama, one analytic step per sentence
(§10-8~10, applies to every report, user decision 2026-10-17).

## Weekly

Maintain the period's market narrative, performance tables and material days. Use
only published daily reports, stored evidence and the verified ledger as specified
in `.claude/RESEARCH_WORKFLOW.md`; do not introduce new research or prices to make
a retrospective idea look timely. Earlier interpretations can be revised openly
when later evidence in the period changes them; preserve what was known at the time.

Synthesize the key market changes, deepen one or two consequential
questions, compare what we expected with what occurred, and carry forward the
conditions that matter for the next period. Include failures and non-reactions.
Counts and correct directions alone never establish an investment edge.

## Editorial acceptance before publication

Apply this alongside source/layout/style gates and the research checks. This is a
human semantic review, not a claim that markers or word counts validate reasoning.
A draft is ready only when all applicable checks below pass:

- The session/period can be understood from its coverage; the main thesis has not
  displaced important contradictory or unrelated market developments.
- The opening identifies the consequential change and a supported decision
  implication; it can honestly conclude that further evidence is needed.
- Market expectations and our interpretation are distinguishable, with the main
  alternative or the evidence gap and a useful next observation.
- An offered idea includes instrument, rationale, horizon/catalyst and relevant
  implementation limitations. A missing input is disclosed at the affected claim.
- Prior judgments are compared fairly; failures, unresolved questions and deliberate
  nonexecution survive. All visible research references match the verified cycle.
- No claim assumes access to private flows or the reader's holdings. Numbers and
  causal certainty survive editing. Prose reads as an analytical report, with
  short contextual definitions when useful and no compulsory lessons or exercises.
- Causal claims are as strong as their evidence. Each 「drove/caused/만들었다/주도했다」
  can name the observation that favours it over the main alternative; otherwise fix it
  as an accuracy error (not by mechanically softening every verb). Explanations that can
  be cause and transmission are not set against each other; one phenomenon does not get
  two different "preferred" explanations; a rebuttal states its reason; an explanation
  is introduced before it is dismissed. A newly set check that both explanations would
  pass is a price condition, not a test of the cause; existing ledger criteria are never
  rewritten during editing.
- Each judgment is explained in one home (headline = conclusion, strategy = interpretation and its
  grounds, asset section = that asset's data, cause analysis and new facts, review =
  what changed); other sections name
  it without re-arguing it, while keeping their own independent judgments and every
  marker-required number. Each paragraph does one job and its last sentence belongs to it,
  not to the next paragraph. Conclusion-first is a section rule (user decision 2026-11-06):
  the section's opening carries its conclusion; later paragraphs may open with a figure or
  with what the previous paragraph established. Section
  contracts (markers, positions, counts, minimum content) outrank this edit
  (`.claude/agents/STYLE_EXEMPLARS.md` §12, user decision 2026-10-31; applies to the
  prose writers compose — generated summaries, contested analysis and code-rendered
  thesis pages are out of scope).

Repair failed items before applying the existing final publication gates. Do not
publish a daily idea merely to fill a section; do not remove source or research
checks to obtain a smoother narrative.

## Memory thesis — stock-specific decision research

Apply this mandate to Samsung Electronics, SK hynix and Micron on their next normal
page generation. `.claude/THESIS_ORCHESTRATOR.md` and `scripts/thesis/CLAUDE.md`
retain the source, numeric, state-transition and no-trigger silence contracts.
Existing published HTML and historical data are not rewritten for this migration.

The sector overview supplies common demand/supply and cycle context; each company
page explains its own hypothesis, supporting metrics, alternative risks, catalysts
and falsifiers. Present valuation as model assumptions with sensitivity, not a
measured market-implied expectation or a promised return. EPS consensus is an
analyst estimate, not proof of what the share price discounts. If expectations or
execution inputs are unavailable, identify the gap and the next evidence needed.

Existing grades are the research system's assessment of the thesis, not a statement
that the reader owns the stock or should trade. Keep their stored vocabulary and
transition rules; explain this distinction next to the decision view. Do not map
another sector's stock to a memory thesis or borrow its catalysts.

Review the existing state/changelog and open questions rather than create a second
US/KR ledger for the same company. New events should explain which original premise
they support or weaken, their source/observation date, and what remains unresolved.
The generator must expose the decision framing in actual output, not only in these
instructions. Change prose in generator sources, render test fixtures in temporary
folders, and leave existing pages untouched until normal generation. Ordinary
price refresh and an analytical thesis revision remain different operations.
