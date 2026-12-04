# Japan daily — macro indicator board (2026-12-04, enhancement ④ stage 1)

User request (12/02): "매크로를 미국식 지표 표로 — 물가·고용·생산·소비별 최근 값·직전 값·추세, 예상치 칸 없음, 공표 당일 숫자는 원출처에서". Stop ① answer: option A, a standing table every day, in two stages (stage 1 = nine easy sources, stage 2 = wages, GDP, machinery orders, jobs-to-applicants, retail, household spending, trade).

## What it fixed (real posts)
- 12/01 post: 「노동력조사 기본집계(10월) | — | 일정」 — no number (CPI, unemployment and IIP were not BOJ series).
- 12/02 post: monetary base printed as 「5,308,554.00」 with no unit (level in 100 million yen).

## Design (codex design review 4 rounds → DESIGN OK; implementation review 1 round → IMPL OK)
1. Marker: snapshot key `macro_board` (list). Absent → old render, credits and gate unchanged (byte-identical).
2. Ten rows (`daily_board.ROWS`): national CPI core / core-core YoY, Tokyo core YoY, CGPI YoY, SPPI YoY (BOJ), unemployment SA, IIP SA month-on-month, Tankan large-manufacturers DI (quarterly), M2 YoY, monetary base YoY. Levels are never printed.
3. Sources: e-Stat keyless file download (`statInfId`, `fileKind`) — national CPI YoY `zmy2025s.csv`, Tokyo `tmy2025s.csv`, unemployment `lt01-a10.xlsx`, IIP `b2020_gsm1j.xlsx` (meti.go.jp blocks scripts). The content-disposition filename and the header columns must match, else that source's rows fail with a reason. BOJ: Tankan `CO` fixed code `TK99F1000601GCQ01000`; the four existing series start 25 months back. BOJ calls stay ≤10.
4. **CPI YoY only from the official YoY files** — dividing the index file differs from the official figure (Tokyo core Nov: computed 2.8 vs official 2.9; national core Sep: 2.2 vs 2.1). IIP MoM from the SA index matches METI (Oct -1.6). BOJ YoY from levels matches the published 11/12 post (CGPI 7.1). Rounding is half-up (`Decimal`).
5. Expected-period check (a surfacing device): expected = `period` of the latest calendar release row on or before today inside the coverage window. Source newer → failed; older and that row is today → pending (old value shown with 「오늘 발표분 미반영」); older and the row is earlier → failed. Outside the window, or no row on or before today (Tankan on 12/04, first row 12/14) → no check, latest value, release date 「—」.
6. Failures never block publishing; reasons go to `fetch_status.macro_board[id]` (only when a row failed).
7. `macro.<i>` on board snapshots comes from the rows (`board_items`): a calendar row's `series` expands to rows (`cpi_national` → core and core-core). `released` items carry the table's own rounded `value`/`prev_value`, `yoy=None`, unit `%` (Tankan `''`); pending/fetch_failed items have every numeric field None.
8. Gate (board snapshots only): `data-ref="macro_board.…"` is a violation; `macro.<i>` fields are limited to `value`/`prev_value`; quarter periods accept 「4분기」 and 「12월 조사」; the allowed-number set drops `macro_board` and keeps only released macro items; on B days `prev_value` takes the same unit and raw-value check as `value`; `board_id` is a meta key.
9. Calendar: the five series (`cpi_national`, `cpi_tokyo`, `labour_force`, `industrial_production`, `tankan`) got `series` = `cov` and `period` from the row name, dates unchanged. `calendar.version` changes (expected).

## Found while running on real data
- Tankan request returned HTTP 400 with a month-form `startDate=202411`: quarterly DBs need `YYYY0Q`.
- Long indicator names pushed values off a 390px screen: names shortened (the measure moved to the caption) and groups became header rows.

## Known limits (out of scope)
- A `data-ref` inside a caption or table cell is not checked by `_check_refs` (true of every table path; never written in 25 posts).
- An unbound figure that equals another allowed source's number passes (value-presence check).
- A BOJ metadata failure takes down all four BOJ rows together (never happened).
- Unverified at commit: e-Stat reachability from GitHub Actions; Tankan same-day API refresh (LAST_UPDATE was the day after the 10/01 release — if late, the row is pending).
