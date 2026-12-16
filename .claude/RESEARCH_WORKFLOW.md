# Research workflow — future reports

Read before researching, writing or reviewing a new US/KR daily or weekly
report. Read `.claude/DESK_REPORT.md` first for the market-coverage and PM-facing sales/research mandate. Use alongside `TRADER_LEARNING.md` (evidence discipline) and the common
writer (prose). Applies to newly authored reports after this change; **never
backfill hypotheses from outcomes or rewrite published reports to add these fields**.
This is research, not an order, portfolio or position-sizing system.

## What the research must answer

Choose one or two central questions before drafting. Broad market coverage remains,
but spend depth on the event or divergence that could change a decision. Initially
concentrate on US releases → policy pricing / yield curve, and US → KR rates / FX
transmission. Other topics need material evidence, not a daily idea quota.

Distinguish observation, insight, investment idea and edge candidate. Never promote
an interesting narrative to a proven edge. For each candidate, identify what price
appears to assume, why our interpretation differs, what could reveal the difference,
and what would falsify it. Unknown market expectations remain unknown. A correct
forecast already priced in may have no investment value.

Research fields are **internal checks, not a fixed paragraph template**. The report
should read as a connected explanation of the question, evidence and decision.
Place the relevant short definition beside the event; recurring theory and extended
limitations belong in learning/recap. Preserve uncertainty next to the affected claim.

## Evidence packet before writing

Use the real JSON shapes and commands in `research/README.md`. `sources` preserve
public evidence bytes, provenance, publication time and collection/observation time.
A source fetched today cannot establish that we knew it yesterday. `recorded_at` is
assigned by the command, not the author. Daily closes do not establish immediate
announcement reactions, and a market-price series is not a survey consensus.

When a release is central, populate the optional `event` packet:
- pre-release expectations: survey / market pricing / press narrative separately,
  exact instrument, reference period, unit and observation time;
- actual release including revisions and the relevant component; write the revision
  in `observation` and preserve its source instead of replacing the prior vintage;
- immediate and closing reactions with instrument and window; use existing canonical
  quotes or a verified source copied into the evidence packet;
- missing expectations, OIS, intraday quotes or components explicitly in `missing`.

Use the collector's public files first. The research step may retrieve a missing
public expectation or policy-pricing observation with source/time evidence; do not
change the canonical price table or invent an unavailable series. No new paid feed
or unsupervised intraday collector is introduced. If pre-event evidence wasn't saved,
explain the event retrospectively and register only the next genuinely future test.
Do not copy a post-event estimate into the pre-event slot.

For idea/edge-candidate records, explain the instrument, why now, catalyst/horizon,
implementation, possible gain/loss drivers and applicable spread, slippage, carry,
roll and financing costs in `trade`. `risk_limit`/`exit` govern the proposed exposure;
`invalidation` concerns the explanation. Do not invent prices, probabilities,
notionals, expected returns or execution data to complete an idea. An observation
or insight may stop short of a trade. Record nonexecution explicitly.

## 미국 정규 일간의 비교 근거

미국 정규 일간에서만 적용한다. 지연 발행과 기존 원장에는 소급하지 않는다.

- 새 가설을 등록하기 전에 시장가격·설문·보도된 견해 중 무엇을 어느 시점에 관측했는지 밝힌다. 같은 기간에 대한 자체 전망과 대조한다. 자료가 없으면 기대는 미상이다. 두 설명이 서로 다른 결과를 예측하는 관측과 반대 증거, 기한 안에 구할 수 있는 출처를 기존 필드에 적는다. 예를 들어 자금조달 부담이 큰 고객만 주문을 늦추는지, 자금 여력이 있는 고객까지 발주를 줄이는지 같은 회계기간의 공시로 확인한다. 가격 방향만으로 원인을 지지하지 않는다.
- 주가 비교가 연구 질문에 맞고 기산일 종가와 비교군을 정할 수 있으면 가설을 처음 등록할 때 작은 JSON 파일을 기존 sources에 한 건 추가한다. source id는 `us_comparison_v1`이다. 공개 가능한 비교 설계이며 별도로 실제 자료의 출처도 기록한다. provenance에는 선택 근거를, published_at과 observed_at에는 실제 작성·확인 시각을 쓴다. 기존 출처 시각 규칙을 지킨다. 파일에는 아래 세 필드만 둔다.

```json
{"start":"2026-12-14","target":["memory/Nvidia"],"peer":["sectors/Technology"]}
```

- 예시 날짜를 복사하지 않는다. start는 가설의 미국 거래일 이상, 시험 시작 거래일 이전의 종가 기준일이다. 시험 시작일과 기한은 원장을 따른다. 종목명은 `scripts/us/daily_research.py`의 ASSETS에 있는 원본 키만 쓴다. 대상과 비교군을 겹치지 않게 선택한다. S&P 500 대비 차이는 자동으로 계산한다. 적절한 비교군이 없으면 이 파일을 만들지 않는다.
- 복기에서는 사전에 정한 방향과 원인 기준을 그대로 적용한다. 원인 판단을 유보했다면 필수 자료 공백, 전제 미충족, 유보 범위, 동시 사건, 두 설명이 같은 결과를 예측한 경우 중 실제 이유와 다음에 확인할 자료를 rationale에 적는다. 발표 직후 시세가 없으면 종가로 그 반응을 추정하지 않는다. 근거가 달라진 부분만 본문에 반영한다.

## Daily — register, revisit, write, check

Use separate roots to avoid US/KR publication branches appending the same file:
`research/us` and `research/kr`. Work from `site/`; scratch inputs and draft copies
live under `.research-drafts/<market>/<report_date>/` (ignored). `D` below is the
actual market report date, never today's machine date. `R` is the corresponding
research root. Commands use paths relative to the repo or absolute paths.

1. Read and validate `R`; a missing ledger bootstraps empty. Read all open hypotheses
   and their original deadlines/conditions. Preserve unresolved hypotheses rather
   than silently replacing yesterday's question with a new one.
2. Use `template --kind hypothesis|review|cycle --market us|kr|jp` to prepare JSON.
   Register zero to two new hypotheses. Set `test_start_at` to the start of the predicted observation window and `deadline` to its end. Only `recorded_at < test_start_at <= deadline` is prospective; a future deadline alone does not make an already observed event a forecast. With zero, record
   the actual no-candidate reason in the cycle. Append reviews for changed evidence;
   for every other open question provide an `unresolved` reason. Do not manufacture
   an alternative: state the evidence gap in the required text field.
3. Append hypotheses, then reviews, then the cycle, in that order:

```sh
python3 scripts/research_ledger.py append --input <hypothesis-or-review.json> --root <R>
python3 scripts/research_ledger.py append --input <cycle.json> --root <R>
python3 scripts/research_ledger.py validate --root <R>
```

   Save the returned cycle ID. Pass the cycle, its referenced records and evidence
   to the writer. Preserve original records; a changed premise becomes a new ID
   referring to the old ID in its explanation. Resubmitting identical input is a
   retry, not a new forecast. Append-only records from failed publication attempts
   remain research history; they are not claims that a report was published.
4. From trading date 2026-12-07 (or any post that already carries it) the markers go
   on 「시장 판단 및 전략」 (`STYLE_EXEMPLARS.md` §14): `data-research-cycle="<cycle-id>"`
   on that `<section>` (US/KR writers write it; in the Japan daily assembly adds it to
   the `comment` tag from the pinned ledger copy and rejects a hand-written one) —
   **no `data-learning` on the section**, so its numbers stay checked. Mark each paragraph that reviews or opens a hypothesis with
   `data-hypothesis="<id>"`. US/KR end the section with `<details data-learning="daily">`
   「판단 기록」, one `<tr data-hypothesis>` per hypothesis of the cycle (all of them;
   `check_research` wants every id present and none outside the cycle). Japan has no
   folded record — every hypothesis is a writer `<p data-hypothesis>`. Older posts keep
   the old place: `data-learning="daily"` and the cycle id on 「시장 판단과 복기」.
   `reviewed_ids` in JSON contains review IDs; HTML uses the referenced hypothesis ID.
   Give unchanged open items a short continuation (US/KR: the table row alone), not a
   fresh essay. With no candidate, explain the actual reason and the central question.
   Research stages/filenames/field names are not reader-facing labels.
5. Preserve the new draft before structural editing, then compare it with the edited
   draft. This comparison never reads or changes an old published post:

```sh
python3 scripts/check_research.py compare --before <draft-before.html> --after <draft-after.html> --out <editorial-review.json>
python3 scripts/check_research.py check --span daily --html <draft-after.html> --root <R> --market <us-kr-or-jp> --date <D> --cycle <cycle-id>
```

   Read the repeated sentences/internal-note hits, then manually confirm that each
   paragraph adds information, the central question is answered, and causal links
   are supported. The metrics are advisory; they cannot judge semantic repetition
   or guarantee good prose. Preserve numbers/qualifiers through existing source
   checks. Run the research check again on the final HTML.
   Japan daily: `check_japan_daily.py` runs this cycle check inside the daily gate on
   the assembled post — the standalone command needs the assembled HTML (the body has
   no cycle tag yet) and `--root $D/root/research/jp`.
6. Publish only after the existing gates and research check pass. Commit the ledger
   and `evidence/` for that market alongside the new post. Do not commit `.lock` or
   scratch files. A research-data error requires correction; lack of an investment
   idea is not an error. No order, portfolio update or new notification is implied.

Hash chains and locks detect local corruption/concurrent appends, not malicious
rewrites or independent-clock proof. Keep Git history. If another branch appended
records, preserve its chain and replay the uncommitted input through `append` after
updating; never concatenate chains or choose one side and lose records. Use the
existing publish retry procedure, and re-run all checks after reconciliation.

## Weekly — deepen the important questions

Read only the period's published reports, existing evidence and the ledger; no new
quote collection is required. Choose one or two consequential hypotheses, including
failures/non-reactions, and explain what changed in our interpretation. Do not turn
five daily summaries into five paragraphs or require a fresh trade idea.

Freeze `AS_OF` once at review start (real timezone-qualified time, not a future
cutoff). `START`/`END` are the aggregate's market-session dates. The summary's record
cohort uses UTC recording dates and carries older open items; label late-recorded
work as such, never shift its registration date to fit the period.

```sh
python3 scripts/research_ledger.py summary --root <R> --market <us-or-kr> --start <START> --end <END> --as-of <AS_OF> --out <research-summary.json>
python3 scripts/check_research.py render --root <R> --market <us-or-kr> --start <START> --end <END> --as-of <AS_OF> --out <research-summary.html>
```

Insert the generated section unchanged alongside the narrative recap. It is the
single source of displayed research counts/outcomes. It reports the cohort and
open/overdue items, not a win-rate or proof of alpha. Keep original title/claim
semantics when discussing evidence; do not import numbers from arbitrary ledger
text into unrelated market prose.

Run `check_period.py` with its normal arguments **plus**
`--research-root <R> --research-as-of <AS_OF> --market <us-or-kr>` in the publish
gate (there is no humanization pass — removed from routines 2026-10-01). It rebuilds
the summary from the verified ledger and accepts its numbers only inside the exact
generated section; the rest of the report retains normal price/number provenance.
Also run:

```sh
python3 scripts/check_research.py check --span weekly --html <draft.html> --root <R> --market <us-or-kr> --start <START> --end <END> --as-of <AS_OF>
```

If the ledger is empty, display that there are no records to evaluate. Never seed
old winning forecasts to make the scorecard look established.
