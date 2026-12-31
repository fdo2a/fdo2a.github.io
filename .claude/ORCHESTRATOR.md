# US Morning Brief — Orchestrator Runbook

**적용 시점:** 2026-09-21 KST 이후 새로 작성하는 보고서는 `.claude/DESK_REPORT.md`와 `.claude/RESEARCH_WORKFLOW.md`를 적용한다. 이미 발행된 파일은 이 전환을 이유로 다시 쓰지 않는다.

You are the orchestrator for the daily US morning market brief. Follow this runbook start to finish.

**Report trading date**: the most recent completed US trading day. **Authoritative source is the committed data file** (STEP 0 below) — trust `report_date` in `data/market_data.json`, which is the S&P 500's actual last-close date. Do NOT compute it from the KST run day; the old weekday-arithmetic rule caused a duplicate-report bug (2026-07-15). Only if no data file exists, fall back to arithmetic: previous US weekday relative to the KST run day (Tuesday KST → Monday US session, … Saturday KST → Friday), stepping back over US market holidays.

The repository fdo2a/fdo2a.github.io is cloned into your workspace as a source (locate with ls / find; if missing, clone https://github.com/fdo2a/fdo2a.github.io). Its .claude/agents/ directory contains the two subagent definitions used in STEP 1 and STEP 2.

## STEP 0 — 커밋된 데이터 파일 확인 (먼저)

**늦은 글(2026-11-27)**: 이 런을 띄운 재시도 루틴 Step 1 의 `routine_due.py us` 줄이 `LATE <D> …` 였으면 아래 0번부터 하지 않고 맨 끝 「늦은 글」 절로 간다 — 잠금을 잡기 전에 세션을 D 로 고정한다.

A GitHub Actions workflow (.github/workflows/collect-market-data.yml) collects canonical yfinance/FRED data in a network-open runner and commits `data/market_data.json`, `data/intraday.json`, `data/econ_indicators.json`, `data/sector_performance.html`, `data/yield_curve.png` before this routine fires. **This is the primary data path** — the routine's own environment blocks finance hosts (Yahoo/FRED/exchanges all 403), so do NOT try to fetch them here.

0. **선점 잠금 — 가장 먼저, 다른 파일을 읽기 전에.** 이 루틴은 푸시 웹훅과 예약 크론으로 하루에 여러 번 뜬다. 2026-09-26 에는 새벽에 10번 떴고 넷이 동시에 작성하다 5시간 한도를 함께 태워 그날 글이 나가지 못했다. 아래 가드는 중복 **발행**만 막고 병렬 **작성**은 못 막는다. 레포 클론으로 들어가자마자:

   ```bash
   bash scripts/ci/run_lock.sh key us > /tmp/us-lock-key && cat /tmp/us-lock-key
   bash scripts/ci/run_lock.sh acquire "$(cat /tmp/us-lock-key)" 120
   ```

**세 번 실패한 글의 복구** — 잠금 획득에 성공하고 출력에 `run_lock: repair`와 방금 잡은 이름이 함께 있으면 즉시 `.claude/REPORT_RECOVERY.md`를 읽고 그 회차에 적용한다. 진단에 따라 원인을 고친 뒤 이 문서의 검토와 발행을 마친다. 신호가 없으면 평소 절차를 따른다.

   키는 뉴욕 기준 세션 날짜라 KST 자정을 넘겨도 같은 세션은 같은 이름이다. **이후 모든 잠금 명령은 `/tmp/us-lock-key` 의 이름을 쓴다** — 다시 계산하지 않는다. **exit 3 이면 다른 런이 작성 중이다 — 아무것도 읽거나 쓰지 말고, PushNotification 도 보내지 말고 「locked by another run」만 보고하고 끝낸다.** exit 4(원격 확인 실패)도 진행하지 않고 그 사실을 보고한다. **exit 6 이면 발행 전 검사가 이 세션을 세워 두었다**(PREPUB_REVIEW §5 — 받아들인 수정을 고치다 멈췄다). 단 출력이 `died while judging or fixing` 이고 `git fetch -q origin main && git cat-file -e "origin/main:posts/$(cut -d- -f2- /tmp/us-lock-key).html"` 가 성공하면(브리프는 이미 나갔다 — 표시를 떼기 전에 죽은 흔적) `bash scripts/ci/run_lock.sh acquire "$(cat /tmp/us-lock-key)" 120 brief-out` 로 넘겨받아 아래로 진행한다(뉴스 이어 쓰기). 그 밖의 exit 6 은 아무것도 읽거나 쓰지 말고 출력 줄을 PushNotification 으로 보내고 끝낸다(사람이 `unhold` 한다). exit 0 이면 아래로 진행한다.

   **살아 있다는 표시**: STEP 2 작성 시작 전과 STEP 3 발행 커밋 직전에 `bash scripts/ci/run_lock.sh renew "$(cat /tmp/us-lock-key)"` 를 한다. **renew 가 exit 3 이면 잠금을 잃은 것이다 — 다른 런이 넘겨받았으니 커밋·푸시하지 말고 끝낸다.** 갱신 없이 120분이 지나면 다음 런이 넘겨받는다(한도로 죽은 런의 잠금).

   **쓰지 않고 끝나는 모든 경로에서는 끝내기 전에 잠금을 푼다** — 멱등 가드로 중단(already published), 수집 뒤에도 데이터가 기대 세션보다 이르거나 불완전해 중단하는 경우 전부: `bash scripts/ci/run_lock.sh release "$(cat /tmp/us-lock-key)"`. 해제는 자기가 잡은 잠금만 푼다. **release 는 ref 를 지우지 않고 `released` 표시 커밋으로 바꾼다**(클라우드는 ref 삭제 push 를 거부한다 — 2026-10-20). release 가 **exit 4·5 면 잠금이 남아 재시도 루틴이 stale 까지 BUSY 로 막힌다** — 이 가드가 평소 알리지 않고 끝나는 경로라도 release 출력을 붙여 PushNotification 으로 보고한다. exit 0 은 풀렸거나 이미 남의 것이다. 작성·발행까지 간 런은 풀지 않는다. **사람이 띄운 복구 런**은 `acquire <키> 0` 으로 즉시 넘겨받는다.

0-1. **멱등 가드 — 이미 나간 글은 절대 다시 만들지 않는다.** `git -C <repo> pull` 후 `data/market_data.json` 의 `report_date` 를 읽는다. 그 값이 **오늘 기대하는 미국 세션과 같고** `posts/<report_date>.html` **과 `news/<report_date>.html` 이 둘 다** 커밋돼 있으면 즉시 중단한다: 파일을 고치지도, 커밋하지도, PushNotification 을 보내지도 말고 「already published」만 보고하고 끝낸다.

   **브리프만 있고 뉴스·산업 브리프가 없으면 이어 쓴다**(2026-09-27 — 9/25 런이 브리프 발행 1분 뒤 5시간 한도로 죽어, 재실행이 이 가드에서 멈췄다). STEP 1~3 을 건너뛰고 **STEP 3.5 만** 한다. 입력은 브리프 **발행 커밋**에서 복원한다 — 그 뒤 수집이 데이터를 덮어썼을 수 있다:

   ```bash
   D=<report_date>; WS=<workspace>          # 두 값을 실제 값으로 바꿔 넣는다
   C=$(git log -1 --diff-filter=A --format=%H -- "posts/$D.html")
   git show "$C:data/market_data.json" > "$WS/market_data.json"
   mkdir -p "$WS/news"
   git show "$C:data/news/$D.json" > "$WS/news/$D.json" 2>/dev/null || rm -f "$WS/news/$D.json"
   git show "$C:data/_collect_status.json" > "$WS/_collect_status.json" 2>/dev/null || rm -f "$WS/_collect_status.json"
   mkdir -p "$WS/news/numbers" "$WS/telegram/numbers"
   git show "$C:data/news/numbers/$D.json" > "$WS/news/numbers/$D.json" 2>/dev/null || rm -f "$WS/news/numbers/$D.json"
   git show "$C:data/telegram/numbers/$D.json" > "$WS/telegram/numbers/$D.json" 2>/dev/null || rm -f "$WS/telegram/numbers/$D.json"
   ```

   수집 장부(`_collect_status.json`)도 같은 커밋에서 꺼낸다 — 뉴스 글 기록(us-news)이 `news/$D.json` 의 해시를 이 장부와 대조한다. 마지막 줄의 `|| rm -f` 는 지우지 않는다 — 리다이렉션이 실패해도 빈 파일이 먼저 생기고, 작성자는 그것을 JSON 으로 읽다 죽는다. 뉴스 파일이 없으면 작성자에게 없다고 넘긴다. `research_notes.md` 는 없다(죽은 런의 워크스페이스와 함께 사라졌다) — ③·④ 업계 뉴스 층을 비우라고 넘긴다. 잠금은 위에서 잡은 그대로다.

   **「기대 세션과 같고」가 조건의 핵심이다.** 커밋된 데이터가 아직 어제 것이면(수집이 밀린 날 — 2026-08-27 이래 정상이다) 그 어제 글이 있는 건 당연하므로, 여기서 멈추면 오늘 글이 영영 안 나온다. 데이터가 낡았으면 가드를 통과시켜 아래 3번의 워크플로 재실행으로 내려보내고, **새 데이터를 받은 뒤 이 검사를 다시 한다**.

   이 루틴은 하루에 여러 번 뜰 수 있다 — 수집 커밋에 걸린 웹훅(레포의 **모든** push 에 반응하고, 현재 두 벌이 걸려 있다)과 예약 크론이 함께 있고, GitHub 예약 실행이 2~5시간씩 밀리므로 순서도 보장되지 않는다. 가드가 없으면 그 여분의 회차가 같은 날 글을 다시 쓴다.

   **발행 커밋 직전에 이 검사를 한 번 더 한다.** 웹훅이 여러 벌이라 두 회차가 거의 동시에 시작할 수 있고, STEP 0 의 검사만으로는 둘 다 통과해 둘 다 쓰게 된다. 커밋 직전에 `git pull` 하고 `posts/<report_date>.html` 이 그 사이 생겼으면 **아무것도 커밋하지 말고 중단한다**. 그 `git pull` 바로 뒤와 push 거절 뒤 `git pull --rebase` 할 때마다 `check_liquidity.py --html posts/<report_date>.html --datadir <workspace> --repo .` 를 다시 돌린다 — 그사이 다른 글이 같은 H.4.1 회차·QRA 문서를 실었으면 `ledger_changed` 로 실패하고, 위 게이트 절의 재계산 고리로 섹션만 다시 써서 커밋한다. push 가 거절되면(이 레포는 KR·thesis 수집이 함께 쓰므로 **우리와 무관한 커밋 때문에도 거절된다**) 강제로 밀지 말고 `git pull --rebase` 후 `posts/<report_date>.html` 이 원격에 생겼는지 확인한다 — 생겼으면 다른 회차가 발행한 것이니 중단하고, 아니면 그대로 다시 push 한다.

1. `git -C <repo> pull` (or re-clone) to get the latest committed data, then Read `data/market_data.json`.
2. If it exists, `report_date` matches today's expected US session (most recent US weekday; if it looks stale by >1 trading day, note it), and `"complete": true` — **copy the five data files to the workspace root** (`market_data.json`, `intraday.json`, `econ_indicators.json`, `sector_performance.html`, `yield_curve.png`) and skip STEP 1's market-data collection entirely. Proceed to STEP 1 for research_notes.md only (the web-research half).
   Also copy the two inherited books if present — they are **non-core**: their absence never blocks publication, and never fails the completeness gate.
   - §9 매크로: `data/macro.json` (yesterday's regime / policy path / transmission), `data/macro_eval.json` (today's verdict — what may move), `data/macro_metrics.json` (axis scores and the new-release list), `data/macro_lens.json` + `data/macro_lens_tables.html` (baselines, decompositions and how-much-is-priced values for the §9 asset view — copy both), and **`data/releases/`** — the primary press releases behind today's promoted indicators, already fetched and committed (`index.json` says which succeeded). Copy the whole `releases/` directory. Missing → the writer opens the book in bootstrap mode.
   - 연준 이벤트: **`data/fed/`** 디렉터리 전체 — `events.json`(오늘 다룰 이벤트와 각 원문의 수집 결과)과 `<key>.txt`(성명·기자회견 전문·연설 원문). **대부분의 날에는 `fresh` 이벤트가 없고, 그런 날은 이 섹션을 아예 열지 않는다.** Missing → the writer omits the section entirely. 원문 텍스트 파일이 인용 대조의 정본이므로 디렉터리째 복사한다.
   - 국채 입찰: `data/auctions.json` 은 **늘** `<workspace>/auctions.json` 으로, `data/auction_table.html` 은 있을 때만 복사한다. `ok: true`·`report_date` 오늘·`today` 비지 않음일 때만 writer 가 「국채 입찰」 섹션을 쓴다(그 밖에는 섹션이 없어야 게이트가 통과한다).
   - 유동성·수급: **`data/liquidity/` 디렉터리 전체**를 `<workspace>/liquidity/` 로 복사한다(`liquidity.json`·`table.html`(있을 때)·`state.json`·`qra/*.txt`). `status: complete`·`report_date` 오늘·`today: true` 일 때만 writer 가 「유동성·수급」 섹션을 쓴다. 실을 회차는 책이 아니라 발행본 원장(`posts/*.html` 의 `data-h41-release`·`data-qra-doc`)이 정한다 — 늦게 확인된 회차도 다음 글이 싣는다.
   - 트렌드 유닛 점검: `data/fund_board.json` 은 **늘** `<workspace>/fund_board.json` 으로 복사하고, `data/fund_board.html` 은 있을 때만 복사한다. JSON 의 `status` 가 `ok`·`partial` 이고 `report_date` 가 오늘이면 writer 가 「트렌드 유닛 점검」 섹션을 쓴다(그 밖에는 섹션이 없어야 게이트가 통과한다). HTML 은 그대로 넣는 생성 블록이다.
   - 움직인 종목: `data/movers.json` 이 있으면 `<workspace>/movers.json` 으로 복사한다(S&P 500 달러 거래대금 상위 60 에서 고른 최대 5묶음 — collector 가 묶음마다 원인을 찾고 writer 가 §12 에 쓴다). 없으면 게이트가 강제하지 않는다.
   - 뉴스: `data/news/[DATE].json`이 있으면 `<workspace>/news/[DATE].json`으로 복사한다. **같은 커밋의 숫자 목록**(`data/news/numbers/[DATE].json` → `<workspace>/news/numbers/[DATE].json`, `data/telegram/numbers/[DATE].json` → `<workspace>/telegram/numbers/[DATE].json`)도 있으면 함께 복사한다 — 숫자 출처 검사가 기사·텔레그램 숫자를 이 목록과 대조한다(없으면 그 숫자는 「확인 불가」로 셀 뿐 막지 않는다). DATE는 `report_date`다. **뉴스·산업 브리프(STEP 3.5)의 입력이다** — 시황 브리프 작성자에게는 넘기지 않는다. 기사마다 `summary_ko`(수집 잡이 만든 한국어 요약)가 들어 있다. 없으면 다른 날짜 파일로 대체하지 않는다.
   - 수집 장부: `data/_collect_status.json` 이 있으면 **늘** `<workspace>/_collect_status.json` 으로 복사하고, 없으면 `rm -f <workspace>/_collect_status.json` 한다. 위 파일들과 **같은 pull 판에서, 같은 때** 복사한다 — 장부는 수집 잡이 그 커밋의 파일마다 적은 해시·실행 ID·세션이라 다른 판과 섞이면 「수집 뒤 바뀜」·「다른 실행」이 된다. 장부만 따로 다시 받거나 고치지 않는다(STEP 1 에서 수집 담당이 돌아온 뒤 같은 판에서 다시 복사하는 것만 예외). **record 부터 마지막 verify 까지 장부를 넣거나 빼거나 바꾸지 않는다** — 꺼진 지금도 장부는 기록의 입력 목록에 실려, 그 사이 바뀌면 verify 가 「입력 데이터가 바뀌었다」로 다시 record 를 요구한다. 1a(`verification.inputs.EFFECTIVE`)를 켜면 검사는 작업 공간의 장부로 수집 자료를 확인한다 — 장부가 없으면 일간·뉴스 글의 수집 자료가 전부 「수집 상태 표시 없음」이 되어 보류된다. 루틴이 직접 수집해 채운 파일(아래 폴백)은 장부와 맞지 않아 그날은 보류된다 — 장부를 고쳐 맞추지 않는다.
3. If `data/market_data.json` is missing, stale, or `"complete": false`, **first re-run the collection workflow**. 이게 1순위다: 2026-08-27 이래 GitHub 예약 실행이 2~5시간씩 밀려 **수집이 이 루틴보다 늦게 도착하는 날이 정상이 됐다**(실측: 예약분이 4~5시간 밀린 날이 여러 번). 수동 dispatch 는 밀리지 않고 즉시 뜬다.

   ```
   gh workflow run collect-market-data.yml -f force=true
   sleep 15
   RUN=$(gh run list --workflow=collect-market-data.yml --event=workflow_dispatch \
           --limit 1 --json databaseId --jq '.[0].databaseId')
   timeout 900 gh run watch "$RUN" --exit-status
   git pull
   ```

   **`gh` 가 없으면**(클라우드 샌드박스, 실측 exit 127) `mcp__github__actions_run_trigger`(`method: run_workflow`)로 걸고 `mcp__github__actions_list`(`method: list_workflow_runs`)로 run id 를 받은 뒤 **`bash scripts/ci/wait_run.sh "$RUN"` 한 번으로** 기다린다(Bash 도구 timeout 을 600000 으로 올린다 — 도구가 먼저 끊으면 같은 명령을 다시 부른다). exit 0 만 성공이다. **Monitor·ScheduleWakeup·짧은 폴링 반복으로 기다리지 않는다** — 깨어날 때마다 전체 컨텍스트가 다시 실린다(2026-09-21 China 실행이 「아직 진행 중」을 확인하느라 수십 턴을 썼다).

   실행 ID 를 집고 `--exit-status` 를 붙인다 — 맨 `gh run watch` 는 엉뚱한 예약 실행을 기다리고, `--exit-status` 가 없으면 실패한 수집도 성공으로 읽혀 낡은 데이터가 그대로 발행된다. If that path is unavailable or still leaves gaps, note exactly which fields `missing` lists and run the full STEP 1 collector to fill the whole set (or just the gaps). The Actions run may have partially failed; treat its output as a starting point, not gospel.

   **폴백이 끝나면 `report_date`와 `complete`를 다시 본다** — 날짜가 여전히 기대 세션보다 이르면 발행하지 않고 중단한다. 뒤의 completeness 게이트는 필드 존재만 보고 날짜는 보지 않으므로, 여기서 막지 않으면 전 세션 자료가 오늘 날짜로 나간다.

   **국채는 기다리지 않는다**(2026-11-07, 수집 16:50 ET 는 2026-11-23) — 발행 커브는 16:00 ET 컷이라 수집 시점에 이미 있다. `missing` 에 `yields/…` 가 있으면 다른 누락과 같이 아래 completeness 규칙대로 한 번 재수집하고, 그래도 비면 알리고 중단한다. 루틴이 16:50 ET 보다 일찍 떴다면 16:50 ET 까지 기다렸다가 수집을 띄운다(미국 종가·아시아 상장 종목 일봉이 16:35-16:50 ET 에 자리 잡는다 — 11/19·11/20 실측).

   **재수집으로 새 판을 받았으면 2번의 복사를 처음부터 다시 한다** — 수집 장부(`_collect_status.json`)까지. 일부 파일만 새 판으로 덮으면 장부의 해시와 어긋난다.

**토큰 규율**: 이 데이터 파일들이 있으면 그 안의 수치를 웹서치로 재확인하지 않는다. 웹 리서치(STEP 1의 리서치 절반)는 뉴스·해석·컨센서스처럼 파일에 없는 것에만 쓴다. 경제지표 Actual/Previous는 econ_indicators.json이 이미 확정했다.

## STEP 1 — 데이터 수집·검증 (subagent: brief-data-collector)

**운용자 대상 시황·리서치:** STEP 1 시작 전에 `.claude/DESK_REPORT.md`를 읽고 그 문서의 Handoff를 수행한다. 기존 시황·수급·뉴스 자료를 유지하면서 `research_notes.md`에 `운용 판단 브리핑`을 추가한다. 작성자에게 이 절과 해당 문서 경로를 반드시 넘긴다. STEP 2 초안 뒤에 그 문서의 Editorial acceptance를 수행한다. 실제 보유·운용제약이 주어지지 않았으면 자산별 조건부 판단으로 쓰며, 새 거래 아이디어가 없는 날도 정상 발행한다.

**리서치 인계:** `.claude/TRADER_LEARNING.md`를 반드시 읽고 Research handoff를 수행한다. 수집·작성 담당에게 해당 문서 경로, 직전 발행본 요약 파일 경로, `research_notes.md`의 `학습·복기` 절을 전달한다. STEP 2 초안 뒤에 그 문서의 Editorial check를 수행하고, 위반 문단을 수정한 뒤 기존 발행 게이트를 통과시킨다. 요약 파일은 STEP 1 전에 레포 클론 루트에서 `python3 scripts/prev_post_digest.py --market us --date [DATE] --repo . --out <workspace>/prev_post.html` 로 만든다 — 커밋된 직전 글에서 코드가 제목·「시장 판단 및 전략」 섹션 통째(2026-12-07 전 글은 전략 코멘트·복기 절)만 글자 그대로 잘라 낸 것이라 글 전체(60-110 KB)를 읽히지 않는다. **직전 판단의 확인 조건·출발 값·기한은 요약의 문장에서 옮기지 않는다 — TRADER_LEARNING Research handoff 1 대로 연구 원장(`research/us`)에서 그 글의 cycle id(`data-research-cycle`)로 찾는다.** 마지막 줄이 `prev_post: bootstrap` 이면 bootstrap 이다. **exit 0 이 아니면(`prev_post: error`) 요약 파일 대신 지금까지처럼 직전 발행본 경로(없으면 bootstrap)를 전달하고** 그 줄을 최종 보고에 옮긴다.

**미국 정규 일간의 가설 비교** — 수집 담당에게 아래 연구 절차의 「미국 정규 일간의 비교 근거」를 맡긴다. 새 가설을 등록할 때 시장 기대와 자체 전망이 갈리는 관측을 확인하고, 주식 비교가 가능하면 원래 가설에 비교 근거를 함께 보존한다. STEP 2의 us_daily_delivery가 전일까지 등록된 가설의 보조 계산을 작성자와 검토자에게 전달한다. 수정 때도 최초 STEP 1 메모를 그대로 사용한다. 발행 전에 보조 계산과 원장 판정이 구분됐는지, 관측으로 가릴 수 없는 원인을 단정하지 않았는지 확인한다. 계산할 수 없는 비교가 있어도 기존 발행 검사는 전부 수행한다.

**앞으로 작성하는 보고서:** `.claude/RESEARCH_WORKFLOW.md`를 읽고 증거 → 가설·복기 기록 → 당일 cycle 순서로 진행한다. 원장은 `research/us`, 원장·증거 파일을 새 발행본과 함께 커밋한다. 기존 발행본은 이 변경의 대상이 아니다. 작성자에게 cycle ID와 모든 미해결 가설을 전달하고, 초안이 아래 검사를 통과해야 한다. 새 자료가 추가되면 cycle도 다시 기록한다.

```bash
python3 scripts/check_research.py check --span daily --html <새 초안> --root research/us --market us --date <DATE> --cycle <CYCLE_ID>
```

발행 뒤 codex 문체 수정도 글에 박힌 cycle 로 이 검사를 다시 돌린다(`scripts/review/style_pass.py`).

If STEP 0 already produced a complete market_data.json/intraday.json/yield_curve.png, you still need **research_notes.md** — launch the collector subagent (or fallback) for the web-research portion only (STEP 2 of the agent file: 시황 동인·채권 맥락·메모리·AI 인프라·경제지표 4축). Otherwise run it in full.

Launch the Agent tool with subagent_type "brief-data-collector", run synchronously (run_in_background: false). Prompt: the report trading date [YYYY-MM-DD], whether market data is already present (and its path), the same-session workspace path to `macro_lens.json` for survey PDFs (brief-data-collector STEP 2-5d), and the instruction to produce any missing artifacts in the workspace root: market_data.json, intraday.json, yield_curve.png (may be skipped if week-ago yields are missing), research_notes.md.

**작성자 모델(2026-10-27)** — 작성자(`brief-report-writer`·`news-industry-writer`)를 부르는 모든 Agent 호출 — 첫 작성, 게이트·조립 실패로 되돌려 고치기, general-purpose 폴백 — 에 `model: "opus"` 를 적는다. 에이전트 머리말에도 같은 값이 있지만 폴백에서는 머리말이 빠진다. 수집 담당 등 다른 서브에이전트는 모델을 적지 않는다(본체 모델 상속). **본체가 직접 쓰거나 고치는 모든 단계는 이 루틴의 모델이 Opus 일 때만 한다** — Agent 도구가 없을 때의 폴백, 작성자 타입이 없을 때의 직접 작성, 「같은 위반 두 번 → 오케스트레이터가 직접 고친다」. 본체가 Opus 가 아니면: 작성자 타입이 없으면 general-purpose 를 `model: "opus"` 로 부르고, 직접 고치는 대신 작성자를 `model: "opus"` 로 한 번 더 부르며, Agent 도구가 없거나 그래도 남으면 잠금을 풀고 중단을 보고한다 — 이 중단은 「중단은 completeness 실패뿐」의 예외다. 설계: `docs/superpowers/specs/2026-10-27-model-routing.md`.

**위임한 것은 다시 읽지 않는다.** 서브에이전트는 **동기**(`run_in_background: false`)로 부르고, 기다리는 동안 아무것도 열지 않는다. 에이전트 정의 파일(`.claude/agents/*.md`), 그 에이전트가 읽을 데이터 파일, 직전 발행본은 오케스트레이터가 읽지 않는다 — **경로만 넘기고**, 돌아온 산출물과 게이트 출력만 본다. 폴백으로 general-purpose 에이전트를 쓸 때도 정의 파일 본문을 붙여 넣지 말고 「이 파일을 먼저 Read 하라」고 경로를 준다. (2026-09-22 KR 실행이 에이전트를 백그라운드로 띄워 두고 지시문 35 KB·데이터 12개·직전 발행본을 다시 읽다가 5시간 한도로 죽었다.)

Fallbacks: if the subagent type is not available, launch a general-purpose agent whose prompt tells it to Read .claude/agents/brief-data-collector.md first and follow it (do not paste the file body), plus the report date. If the Agent tool itself is unavailable, execute that file's instructions yourself, in full, before continuing.

**수집 담당이 돌아온 뒤 — 수집 장부를 다시 맞춘다(2026-11-22).** 수집 담당은 커밋된 완성본을 찾으면 자료 파일을 스스로 작업 공간에 복사하지만 장부는 다루지 않는다(그 지시문에는 장부가 없다 — 넣지 않는다). 그래서 돌아오면 **레포 클론을 pull 하지 않은 그대로**, 작업 트리가 아니라 **커밋 판**과 견준다: `C=$(git -C <repo> rev-parse --verify HEAD) && git -C <repo> show "$C:data/market_data.json" | cmp -s - <workspace>/market_data.json`. 작업 트리의 `data/` 는 수집 담당이 레포 안에서 수집기를 돌리면 새 자료로 덮여 옛 장부와 「같다」고 나오므로 쓰지 않는다. 같으면(커밋된 판을 복사한 것) 그 같은 커밋에서 **장부만** 다시 꺼낸다 — `git -C <repo> show "$C:data/_collect_status.json" > <workspace>/_collect_status.json 2>/dev/null || rm -f <workspace>/_collect_status.json`(커밋에 없으면 `<workspace>/_collect_status.json` 을 지운다). 자료 파일은 다시 복사하지 않는다(수집 담당이 스스로 만든 파일을 레포 판으로 덮지 않는다). 다르면(수집 담당이 스스로 수집해 채웠다) 장부를 복사하지도 고치지도 않는다 — STEP 0 의 로컬 폴백과 같이 1a 를 켠 뒤에는 그날 보류된다. 수집 담당을 다시 돌렸으면 이 확인도 다시 한다. 이 뒤로는 STEP 0 의 규칙 그대로다: record 부터 마지막 verify 까지 장부를 넣거나 빼거나 바꾸지 않는다.

Gate before proceeding: market_data.json parses as JSON with non-null indices/sectors/yields; intraday.json parses; research_notes.md exists. Use the latest confirmed economic indicators in the daily tables. The release analysis covers the report session’s releases. If `data/macro_metrics.json` lists `headline_releases`, research_notes.md must also carry section ⑧ (신규 발표 해부) with an entry per release — or an explicit note that the primary release could not be reached. For each survey release selected by STEP 2-5d, check that research_notes.md ⑩ records its source and verified findings or explains why the original could not be checked. If the gate fails, relaunch the subagent once with the specific error details; if it fails again, fix the gaps yourself using the agent file's instructions.

**Completeness gate (사용자 지시 2026-07-14 — 완성본만 발행)**: the canonical dataset must be COMPLETE before STEP 2 — indices 6종(3대 지수+러셀+Growth/Value), sectors 11종 전부(XLRE 포함) + sector_performance 5기간, yields 2Y/5Y/10Y/30Y + curve chart, FX 4종, commodities 4종(두 그룹은 그날 16:00 ET 컷 행, `basis: close_1600_et` — 일봉으로 채운 행은 `missing` 에 `…/basis` 로 남는다), memory 6종, AI infra 5종. "미확인이라 표에서 제외" 처리는 발행 사유가 아니라 발행 중단 사유다. Yields are the **16:00 ET cut** (2026-11-07, `scripts/us/yield_cut.py`): per tenor the Naver intraday snapshot nearest 16:00 ET within 15:45–16:15, all four from one vendor (Naver, else CNBC/Tradeweb), prior session and week-ago picked by the same rule from `data/yields_1600.json`. **Never fill from closes, Yahoo (^TNX ends 15:00 ET) or FRED** — a mixed basis is the Brent bug. The gate requires level, `basis: cut_1600_et`, prior-session `bp` and `week_ago` per tenor (`yields/<T>`, `…/basis`, `…/prev`, `…/week_ago`). If primary sources (yfinance/FRED) are blocked, retry via alternative canonical routes (FRED CSV via curl, exchange sites — not for yields) until complete. If the dataset still cannot be completed, DO NOT publish a partial report to any channel — send a PushNotification listing exactly which fields are missing and why, and stop.

## STEP 2 — 리포트 작성

**미국 일간의 공통 작성·검토 기준** — 정규 작성과 기본 작성, 수정 모두에 적용한다. 미국 일간의 기준 보고서는 `posts/2026-12-15.html` 최종 수정본이다. 작성자는 시장 요약과 전략, 가설 추적, 거시경제 소제목과 트렌드 유닛 해설을 참고한다. 작성자와 검토자는 `.claude/agents/brief-report-writer.md`의 「가설 추적」, 「초안 편집」, 「금융 표현과 판단 근거」에 따라 그날의 자료로 판단을 검증한다. 편집 뒤에도 시장과 자체 전망의 차이, 가설의 중간 성과와 최종 평가 조건, 주요 지표와 자산 가격의 관계가 본문에서 읽히는지 확인한다. 글자 수를 맞추려고 근거를 덜어내지 않는다.

작성자는 제출 전에 「미국 일간 본문」 경고가 나온 문단을 다시 읽는다. 같은 구절이 여러 번 나오면 각 문맥을 따로 확인한다. `data-asset-view` 안의 방향 요약 아래에는 자산명만 굵게 표시한 일반 본문 일곱 문단을 쓴다. 기준일은 수치별 표식을 유지하고 같은 문장에 같은 날짜가 이어질 때 한 번만 보이는지 확인한다. 고친 뒤 조립과 검사를 다시 한다. 문체 경고만으로 발행을 중단하지 않는다.

### 정규 미국 일간의 Codex 작성과 Codex 독립 검토

STEP 0에서 미국 일간이 아직 없고 정규 세션의 STEP 1을 마친 경우에만 `config/us_daily_roles.json`의 `us`를 확인한다. 설정을 읽지 못하면 중단한다. false면 기존 STEP 2부터 그대로 진행한다. 이미 발행된 일간과 이어 쓰는 뉴스, LATE, 수동 복구는 대상에서 제외한다.

**true이면 다음 절차가 STEP 2~3의 작성자 호출·수정·검토·푸시 지시보다 우선한다.** STEP 1의 연구 원장을 마무리하고 최초 잠금 키와 수집 커밋을 유지한다. STEP 2의 텔레그램 파일을 고정하고, 최초 작성 전과 커밋 전 잠금을 갱신한다. `D`는 수집판의 거래 날짜, `WS`는 레포 밖의 기존 작업 공간, `CYCLE_ID`는 STEP 1에서 방금 만든 연구 주기다. 레포 루트에서 아래 명령을 한 줄씩 실행한다.

```bash
BASE=$(mktemp -d /tmp/us-author.XXXXXX)
N="$BASE/candidate"
H="$WS/morning_brief_$D.html"
git show HEAD:data/market_data.json | cmp - "$WS/market_data.json"
git show HEAD:data/macro.json | cmp - "$WS/macro.json"
python3 -m scripts.ci.us_daily_delivery start "$D" "$N" --cycle "$CYCLE_ID" --notes "$WS/research_notes.md"
python3 -m scripts.ci.us_daily_delivery finish "$D" "$N"
```

- `start`는 한 번만 실행한다. 응답이 끊겨도 요청 파일이 있으면 같은 폴더에서 `finish`로 조회한다. 종료 코드 11이면 같은 명령을 반복한다. 12는 잠금 상실이다. 뉴스까지 중단한다. 다른 실패도 발행을 막는다. 원고를 받기 전 실패라면 최초 잠금을 해제하고 이유를 알려 기존 재시도에 맡긴다. 검토 중단은 PREPUB_REVIEW §5로 보낸다. 검토 후 판정 표시가 붙은 잠금을 풀지 않는다.
- 비공개 실행에서 Codex가 집필·수정하고 독립된 Codex 세션이 별도 사본에서 원고와 새 거시경제 판단을 검토한다. 직접 작성·수정하거나 다른 작성자를 부르지 않는다. 승인된 파일을 복사한다. `draft.html`은 `$H`, `first.html`은 `$WS/numsrc_first.html`, `macro_next.json`은 `$WS/macro_next.json`으로 둔다. `$N/removed.json`이 있으면 작업 공간에 같은 이름으로 복사한다. 이전 실행의 삭제 목록을 재사용하지 않는다. 첫 제출판도 덮어쓰지 않는다.
- 기존 STEP 2의 편집 기준·문장 수치 표본 대조·수치 출처·연구·색상·조판·문체·`run_gates.py check`를 모두 확인한다. 수치 채우기와 조판은 비공개 작성자가 마쳤다. 재검사 후 원고가 달라지면 중단한다. 승인 후 수정이 필요한 별도 편집이나 편집자 노트가 있으면 검토를 거치지 않은 판을 내지 않는다.
- STEP 2.7과 PREPUB_REVIEW §1의 추가 검토는 `submit --section us`에 `--reviewer codex`를 붙이고 `--notes "$N/review-notes.md"`를 쓴다. §2의 근거 대조·잠금 표시를 유지한다. 기각 근거를 기록한다. 수정할 사실 지적이 없으면 실제 기각 수와 반영 0으로 `facts-done`을 실행한다. 수정이 필요하면 다음 절차를 한 번만 진행한다. 문체 후보는 기록한다. STEP 2.6이 켜져 있다면 편집으로 판을 바꾸지 말고 보류한다.
- 추가 검토가 사실 오류를 찾았다면 `facts-done` 전에 아래 명령으로 같은 작성자에게 돌려보낸다. 최초 자료와 연구 노트를 변경하지 않는다. 최초 검토 폴더와 원고는 그대로 남긴다.

  ```bash
  bash scripts/ci/run_lock.sh renew "$(cat /tmp/us-lock-key)" fixing
  PARENT="$N"
  EARLIER="$PREPUB_DIR"
  N="$BASE/correction"
  python3 -m scripts.ci.us_daily_delivery start "$D" "$N" --cycle "$CYCLE_ID" --notes "$WS/research_notes.md" --parent "$PARENT" --review "$EARLIER"
  python3 -m scripts.ci.us_daily_delivery finish "$D" "$N"
  ```

  `finish`와 잠금 규칙은 첫 요청과 같다. 수정 요청 실패는 아래 「미국 시황 수정 중 마지막 복구」 1에 해당할 때만 한 번 복구한다. 이외의 실패나 보류 판정은 §5로 넘어간다. 승인되면 기존 첫 원고와 `$N/first.html`이 같은지 먼저 확인한다. 수정 원고와 판단·삭제 내역을 다시 복사해 위 검사를 전부 반복한다. 최초 지적이 모두 해결됐을 때만 새 `PREPUB_DIR`로 수정본을 별도 Codex 세션에 다시 제출한다. 이전 검토문과 섞지 않는다. 새 사실 오류가 남으면 아래 「미국 시황 수정 중 마지막 복구」 2를 적용한다. 통과하면 새 검토의 실제 기각 수와 반영 0으로 수정본에 `facts-done`을 찍고 첫 검토에서 고친 내용과 건수는 최종 보고에 따로 적는다.
- STEP 3에서 이 경로에 한해 `prepub_review.py record`에 `--us-codex-author`를 붙인다. 원고·차트·매크로 승격, 목록·사이트맵 갱신, 두 검증 기록 생성을 유지한다. 최초 수집판은 수정과 추가 검토가 끝날 때까지 유지한다. 이 경로에서는 STEP 3의 커밋 전 동기화에 `git pull` 대신 `git fetch origin main`을 쓰고 원격의 중복 발행 여부와 유동성을 다시 확인한다. 검토 중 당일 뉴스 전용 자료나 기업 공시 수집 자료가 갱신되거나 한국 일간·뉴스가 발행되면 `us_daily_delivery`가 중간 변경을 하나씩 검사한다. 재개할 때는 최초 미국 수집판과 승인 원고를 유지하고 최신 목록과 사이트맵에 미국 글만 추가한다. 검사에서 거부한 변경이나 이미 편집한 사이트맵과의 충돌은 덮어쓰지 않고 중단한다. `run_gates.py record`와 `verify --index`가 모두 0인 경우에만 `python3 -m scripts.ci.us_daily_delivery staged "$D" "$N"`을 실행한다. 통과하면 커밋한다. `verify --rev HEAD`가 0이면 푸시 직전에 같은 명령의 `staged`를 `committed`로 바꿔 한 번 더 대조한다. 실패하면 발행·뉴스를 중단한다. 재배치·강제 푸시 없이 검증한 원격판의 자식 커밋만 일반 푸시한다.
- 응답 유실·거절 때는 원격을 다시 받아 내 발행 커밋이 원격 이력에 있고 해당 날짜의 글과 두 기록이 내 커밋의 바이트와 같을 때만 완료로 본다. 판정이 모호하면 재전송하지 않고 중단해 기존 복구 절차로 보낸다. 성공하면 STEP 3의 잠금 표시 해제 뒤 STEP 3.5부터 기존 뉴스를 이어 간다. 다음 정규 실행부터 기존 방식으로 복귀하려면 설정을 false로 되돌린다. 발행한 글은 다시 쓰지 않는다.

#### 미국 시황 수정 중 마지막 복구

위의 최초 수정 요청을 보낸 세션에서만 적용한다. 보류를 풀지 않는다. `PARENT`는 최초 승인 폴더, `EARLIER`는 그 승인본에 대한 추가 검토 폴더, `CORRECTION`은 첫 수정 요청 폴더로 끝까지 고정한다. `finish`의 11은 계속 조회하고 12는 즉시 중단한다. 나머지 오류 중 다음 두 경우에만 위 §5로 가기 전에 한 번 복구한다.

1. 첫 수정 요청이 접수됐고 `finish`가 `Private approval run changed or did not succeed`로 종료됐다면 `REVIEW="$EARLIER"`와 `MODE=--rejected`를 쓴다. 아래 명령이 해당 실행의 두 번째 원고가 실제로 반려됐는지 확인한다. 실패한 원고는 가져오지 않는다.
2. 첫 수정본이 승인됐지만 새 추가 검토의 지적을 동결 자료와 대조해 실제로 고칠 사실 오류가 남았다면 `REVIEW="$PREPUB_DIR"`와 `MODE=--reviewed`를 쓴다. 고칠 내용 없이 이전 자료에서 확인한 지적은 기각 근거를 남긴다.

```bash
CORRECTION="$BASE/correction"
N="$BASE/recovery"
bash scripts/ci/run_lock.sh renew "$(cat /tmp/us-lock-key)" fixing
python3 -m scripts.ci.us_daily_delivery start "$D" "$N" --cycle "$CYCLE_ID" --notes "$WS/research_notes.md" --parent "$PARENT" --review "$REVIEW" "$MODE" "$CORRECTION"
python3 -m scripts.ci.us_daily_delivery finish "$D" "$N"
```

명령은 한 줄씩 실행한다. 잠금 상실은 즉시 중단한다. 보류나 오류는 §5를 따른다. 접수 응답이 끊겼을 때는 위와 같이 같은 요청의 상태만 확인한다. 승인되면 첫 원고 일치, 삭제 이력과 지금까지 받아들인 모든 지적을 대조하고 위의 수정본 재검사, 새 폴더에서 Codex 추가 검토와 판정, STEP 3의 staged·committed 대조까지 모두 똑같이 한다. 사실 오류가 남거나 자료를 확인할 수 없으면 §5로 보류한다. 이 절을 다시 실행하지 않는다. 시황이 올라가면 STEP 3.5로 진행한다.

### 기본 작성 절차 (brief-report-writer)

**시황 브리프에는 오늘의 뉴스·메모리/DRAM·AI 인프라·MLCC 가 없다**(2026-09-26 사용자 지시) — 네 섹션은 STEP 3.5 의 둘째 글 「뉴스·산업 브리프」로 옮겨 갔다. 작성자에게 그 섹션을 쓰라고 하지 않는다.

**텔레그램 스냅샷(2026-11-06) — 작성자를 부르기 직전에 한 번, 어느 경로로 왔든 같은 방법으로:** `D=<report_date>; rm -f <workspace>/telegram.json; C=$(git -C <repo> rev-parse --verify HEAD) && [ -n "$C" ] && git -C <repo> show "$C:data/market_data.json" | cmp -s - <workspace>/market_data.json && { git -C <repo> show "$C:data/telegram/$D.json" > <workspace>/telegram.json 2>/dev/null || rm -f <workspace>/telegram.json; }`. 워크스페이스의 시장 데이터가 그 커밋의 것과 **바이트까지 같을 때만** 그 커밋의 텔레그램을 쓴다 — 로컬 수집 폴백, 복사 뒤 재수집처럼 판이 어긋나면 텔레그램 없음이다. 파일의 `report_date` 가 `$D` 가 아니면 지운다(다른 날짜로 대체하지 않는다). 이 한 판을 작성자와 `check_telegram.py` 가 같이 쓴다. 없으면 작성자 프롬프트에 「텔레그램 없음」이라고 적고, 있으면 경로를 입력 목록에 넣는다. `stats`(항목·요약·실패 채널) 한 줄을 최종 보고에 옮긴다. 규칙: `.claude/agents/brief-report-writer.md` 「텔레그램 견해·의견」, 설계 `docs/superpowers/specs/2026-11-06-telegram-source.md`.

Launch the Agent tool with subagent_type "brief-report-writer", run synchronously. Prompt: the report trading date, the list of input files from STEP 1 (**including macro.json / macro_eval.json / macro_metrics.json / macro_lens.json / macro_lens_tables.html if present**), and the required outputs in the workspace root — morning_brief_[YYYY-MM-DD].html (the writer authors only `.body.html` + `.meta.json` and assembles them with `scripts/render_post.py`; head, CSS, top bar and nav come from the shell) **plus macro_next.json** (the updated macro book; the input macro.json must be left untouched). Same fallbacks as STEP 1 (agent file: .claude/agents/brief-report-writer.md).

**발행 게이트** — 아래를 레포 클론에서 돌린다. 하나라도 실패하면 **출력에 찍힌 위반을 그대로** writer 에게 넘겨 다시 돌린다(게이트가 무엇을 막는지는 출력이 말한다 — 게이트 소스를 읽지 않는다). 표식을 지우거나 게이트를 우회하지 않는다.

(a) `grep -c '확인필요' <html>` = 0. (b) **수치 대조는 `check_numbers.py` 가 한다**(2026-11-07) — 시장 표 6종의 칸은 전수로 막고, 문장 수치는 자산·단위로 정해지는 것만 대조한다. 문장 층이 경고(`경고(문장)`)인 동안(`config/number_audit.json`, 문장 수치 검사가 막기(block)로 바뀔 때까지)은 **문장 수치 5개 이상**을 `grep -o '4\.62' <html>` 식으로 원본과 계속 대조한다 — HTML 전체(~34K 토큰)를 읽지 않는다. 수치 창작 금지, 미확인은 삭제·재구성.

**조립 순서(2026-11-27)**: 작성(render_post) → `fill_numbers.py` → `apply_readability.py` → `apply_colors.py` → `run_gates.py check` → 위반이면 작성자 수리 → **처음부터**(수리 뒤 다시 render 했으면 fill 부터). 검사 목록에 `check_readability`·`check_style` 이 있으므로 조판을 검사 앞에 둔다.

```bash
# 처음 돌리기 전에 한 번만: cp <workspace>/morning_brief_[DATE].html <workspace>/numsrc_first.html  (다시 덮지 않는다 — 채우기 전 초안)
python3 scripts/fill_numbers.py --market us --date [DATE] --html <workspace>/morning_brief_[DATE].html \
        --datadir <workspace> --repo <repo> --meta <workspace>/morning_brief_[DATE].meta.json --report <workspace>/fill_report.json
python3 scripts/apply_readability.py <workspace>/morning_brief_[DATE].html
python3 scripts/apply_colors.py <workspace>/morning_brief_[DATE].html
python3 scripts/run_gates.py check --market us --date [DATE] --html <workspace>/morning_brief_[DATE].html \
        --datadir <workspace> --repo <repo> --tg <workspace>/telegram.json --cycle <CYCLE_ID> \
        --first-html <workspace>/numsrc_first.html
```

**채우기(`fill_numbers.py`, 2026-11-27)**: `data-ref` 칸 안 숫자를 코드가 칸 값으로 다시 쓰고, 관측일이 글 날짜와 다른 칸 옆에 「(M월 D일 기준)」을 찍는다. exit 1 = 쓴 값 ≠ 칸 값·모양 규칙 위반·풀 수 없는 칸 — 찍힌 줄(칸 이름표·쓴 글자·칸 값으로 찍은 글자)을 그대로 작성자에게 넘긴다. exit 2 = 입력 오류(중단·보고). 적용일(`common.numsrc.FILL_EFFECTIVE`) 전 글은 아무것도 바꾸지 않는다.

**숫자 출처 검사(`check_number_sources`, 2026-11-20 — 필수. `FILL_EFFECTIVE` 이후 글은 위반이 있으면 막는다, 2026-11-27)**: 막는 판의 위반은 칸 숫자의 자료와 다름·표식 오류·칸 무효·기준일 없음, block 구역(`config/number_fill.json` — 2026-11-30 글부터 섹터 기간별 수익률·FX·원자재. 오늘의 장·주식·채권·트렌드 유닛 점검은 warn — 칸 달기가 자리 잡으면 켠다)의 칸 없는 자료 숫자, 첫 판에서 사라졌는데 `<workspace>/removed.json` 에 적히지 않은 숫자다. 작성자 수리 2회 뒤에도 남으면 발행하지 않는다. **첫 판 뒤에 문장을 고쳐 숫자를 뺀 사람은 누구든**(작성자·오케스트레이터 직접 수정·발행 전 검토 반영) `removed.json` 에 덧붙인다 — 검사 결과 JSON 의 `removal.wanted` 항목(`number`·`sentence` — `run_gates.py` 가 찍는 그 검사기 출력 안)을 그대로 옮기고 이유(출처 없음·칸 없음·문장 고쳐 씀)를 단다. 그 전 글은 아래처럼 참고다. 글의 모든 숫자를 「자료로 확인 · 기사와 일치 · 텔레그램 글과 일치 · 검색 발췌와 일치 · 세지 않은 숫자 · 확인 불가」 중 하나로 센다. 첫 판(`numsrc_first.html`)은 **게이트를 처음 돌리기 전 초안을 한 번 복사한 것**이다 — 최종 기록이 첫 판에서 확인 불가였던 숫자가 고쳐졌는지·문장째 사라졌는지를 적는다. 확인 불가를 줄이는 수정은 셋뿐이다: ① 맞는 표식을 단다(`brief-report-writer.md` 「숫자 출처 표식」) ② 값을 칸 값으로 고친다 ③ 출처에 정말 없으면 숫자를 빼고 최종 보고에 적는다. 작성자에게 최대 2회 넘기고, 그 뒤 남은 확인 불가는 기록에 실린 채 발행한다(막는 판에서는 block 구역의 확인 불가가 남으면 발행하지 않는다). 아래 「중복 수치 삭제」는 이 검사의 확인 불가에 쓰지 않는다.

**실행 목록은 `config/prepub_gates.json` 하나다**(2026-11-08) — 위 한 줄이 목록의 검사기를 전부 돌리고 검사기마다 `== 이름 [필수|참고] 상태` 와 출력 원문을 찍는다. exit 1 = 필수 검사가 실패했거나 **판정 불가**(검사기가 돌지 못함 — 통과가 아니다). 검사기를 따로 하나씩 돌려 목록을 대신하지 않는다. 아래 설명은 검사기별 계약이다.

- `check_fund.py` — 생성 블록은 다시 그린 것과 바이트가 같아야 한다. 블록 안을 고치지 말고, 해석 문단(`data-fund`)만 고친다. 「편입·비중 확대·매수하」 같은 권고 어휘가 섹션에 있으면 막힌다.
- `check_sector_perf.py` — 섹터 기간 수익률 표가 그날 섹터 등락률과 같은 회차여야 한다. 낡은 행을 손으로 채울 때 `sectors` 만 고치지 말고 **같은 회차의 `sector_performance` 행 전체와 `data/sector_performance.html`** 을 함께 옮긴다(2026-10-12 한 글에서 커뮤니케이션서비스가 +0.97%·-1.51% 로 갈렸다). 표 안 숫자를 손으로 고치지 않는다.
- `check_fed.py` — **침묵이 기본값이다.** 신선한 tier-1 연준 이벤트가 없는 날 섹션을 열면 막힌다.
- `check_numbers.py` — 표 칸 하나하나가 행·열이 가리키는 데이터 값을 인쇄 자릿수로 반올림한 것이어야 한다. 표의 행 이름·열 이름을 바꾸거나 행·열을 더하면 막힌다(지도에 없는 표). 위반 줄이 가리킨 칸만 데이터 값으로 고친다. `경고(문장)` 줄은 막지 않지만 그 문장을 원본과 다시 본다. 집계 줄의 「미검증」은 프로그램이 대조하지 못한 수치 수다. exit 2 는 통과가 아니다(데이터 날짜가 글 날짜와 다르면 2).
- `check_auction.py` — 「국채 입찰」도 침묵이 기본값이다. 그날 이표채 결과가 없거나 `auctions.json` 이 낡았으면 섹션을 열면 막히고, 결과가 있는데 섹션이 없어도 막힌다. 표는 `auction_table.html` 그대로.
- `check_liquidity.py` — 「유동성·수급」도 침묵이 기본값이다. 실을 H.4.1 회차·분기조달계획 문서가 없으면 섹션을 열면 막히고, 있으면 없어도 막힌다. 표는 `liquidity/table.html` 그대로, 해석은 표식 문단으로만. **첫 위반 줄이 `ledger_changed:` 면** 수집 뒤 다른 글이 같은 회차를 실은 것이다 — `python3 scripts/build_liquidity.py --datadir <workspace> --repo <repo> --recompute` 를 돌리고 writer 에게 **「유동성·수급」 섹션만** 새 `liquidity/table.html` 로 다시 쓰게 한 뒤 게이트를 전부 다시 돈다. 이 고리는 최대 2회, 그래도 `ledger_changed` 면 중단·보고(회차는 원장에 없는 채로 남아 다음 글이 싣는다).
- 비-코어 입력(`price_context`·`session`·`calendar.json`·뉴스 수집분)이 없는 날도 표식 대조는 그대로 돈다 — 수집이 실패한 날이 창작이 실릴 확률이 가장 높다.

**가독성·문체 = 초안 수리 루프 (실패로 루틴을 끝내지 않는다)**

1. (위 조립 순서 그대로 — 수리한 초안은 fill 부터) `python3 scripts/apply_readability.py <html>` → `python3 scripts/apply_colors.py <html>`(방향색; `--check` 는 미적용이면 exit 1) → `python3 scripts/check_readability.py --strict --no-inline-images <html>` 과 `python3 scripts/check_style.py <html>` 의 전체 출력을 저장한다. 문체 검사는 항상 돈다.
2. 실패하면 writer 를 **전체 보고서를 유지한 채 위반 문단만 수정하라**는 지시와 검사 원문으로 다시 돌리고, 데이터 정본·표를 재대조한 뒤 apply → check 를 반복한다.
3. 같은 위반이 두 번 연속 남으면 오케스트레이터가 그 문단을 직접 고친다(긴 문장 분리 → 중복 수치 삭제 → 산문 반올림 — 숫자 출처 검사의 확인 불가는 이 대상이 아니다). **통과할 때까지 계속한다.**

가독성 실패는 초안 반려일 뿐 미발행 사유가 아니다 — 중단 알림을 보내지 않는다. 중단은 데이터 정본이 끝내 완성되지 않을 때(completeness gate)뿐이다.

각 게이트가 막는 조건의 상세와 이력: `docs/superpowers/specs/2026-09-24-instruction-history-archive.md` 「STEP 2」.

## STEP 2.5 — 번역투 점검은 작성자 마감에서 한다 (2026-10-22)

**루틴에 따로 윤문하는 단계는 없다** — Claude 윤문(humanize-korean)은 9/27 에 뺐고, 발행 뒤 로컬 러너의 codex 문체 몫은 2026-11-06 부터 지적만 남긴다(`review_gate.STYLE_REWRITE`). 발행 전 흐름 편집은 STEP 2.6(기본 꺼짐)이다.

2026-10-22 사용자 지시 「발간 직전에 번역투만 점검·수정」은 **작성자 지시문의 「번역투 점검 — 마감의 첫 단계」** 가 맡는다. 작성자가 `scripts/scan_translationese.py` 로 자리를 찾아 자기 문장을 고치고, 그 판이 STEP 2 게이트를 지난다. **오케스트레이터는 대신 고치지 않는다** — 근거와 문맥을 가진 작성자만 「에 대한」을 지워도 뜻이 그대로인지 안다. 게이트를 다 통과한 판으로 `python3 scripts/scan_translationese.py <html> | tail -1` 을 돌려 남은 개수를 최종 보고에 옮긴다(발행을 막지 않는다). 설계와 거절된 세 안: `docs/superpowers/specs/2026-10-22-pre-publish-translationese.md`.

## STEP 2.7 — 발행 전 검토 (STEP 2.6 보다 먼저)

미국 일간 설정이 true인 정규 실행은 STEP 2의 Codex 독립 검토 지시를 따른다. 아래 기본 검토는 그 외의 경우에 적용한다.

`.claude/PREPUB_REVIEW.md` 를 따른다 — 초안을 비공개 레포 `fdo2a/review-runner` 의 codex 검토에 보내고(REST 로 띄운다), 받은 지적을 근거와 대조해 고친 뒤 발행한다. **검토를 끝내지 못하면(실패·한도·25분 마감·고치다 막힘) 발행하지 않는다** — PREPUB_REVIEW §5 로 글을 세우고 끝낸다(STEP 2.6·3·3.5·4 없음, 뉴스·산업 브리프도 내지 않는다, 2026-11-22). 기다리는 동안 9분마다 `bash scripts/ci/run_lock.sh renew "$(cat /tmp/us-lock-key)"`. STEP 2.7 에서 STYLE_CLOSE 를 탔으면 STEP 2.6 은 건너뛴다. **판정 표시(`renew … judging`)를 단 뒤에는 STEP 3 이 「커밋하지 않고 잠금 해제」·`run_lock.sh release` 라고 하는 모든 자리가 PREPUB_REVIEW §5(세우기)다** — 그 문서의 판정 표시 절.

## STEP 2.6 — 문체 마감 (꺼져 있으면 건너뛴다, 2026-11-06)

`python3 scripts/close_guard.py enabled` 가 `close: off` 면 아무것도 읽지 않고 STEP 3 로 간다(기본값 — `config/style_close.json`). `close: on` 이면 `.claude/STYLE_CLOSE.md` 의 A 를 `H=morning_brief_[DATE].html`·`M=us` 로 따르고, STEP 3 에서 같은 파일의 B 를 함께 한다. **STEP 2.7 이 돌았으면** A 가 끝나 `$H` 가 정해진 직후(approved 든 pre 판이든) `python3 scripts/prepub_review.py seal --dir "$PREPUB_DIR" --html "$H" --why style` 를 한다 — 발행 전 검토의 문체 후보가 0 이라 그쪽에서 봉인하지 않은 날, 이 봉인이 없으면 STEP 3 의 `record` 가 「판정을 마친 판과 다르다」(exit 10)로 멀쩡한 글을 세운다. exit 10 이면 PREPUB_REVIEW §5. 마감은 좁은 편집자 `narrow-editor` 호출(edits JSON — 그 타입이 없으면 작성자 재호출) → guard → 검사자 `close-meaning-checker` → 게이트 전체 재실행 순이고, 편집·검사가 실패하면(STYLE_CLOSE 의 Z·게이트 복원) 게이트를 이미 지난 판(pre)으로 발행한다. STYLE_CLOSE 가 「발행 중단」이라고 한 자리(해시 불일치·복원한 pre 도 게이트 실패·leak-compare 등)는 중단한다.

**STEP 2.6 이 돌았으면** 마감한 판으로 `check_telegram.py` 를 한 번 더 돌린다 — 흐름 편집이 표식 밖으로 문장을 옮길 수 있다.

## STEP 3 — Publish to the blog (GitHub Pages 루트 사이트)

Site base URL: https://fdo2a.github.io/

1. Copy the report HTML into the repo as posts/[YYYY-MM-DD].html. **Inject nothing** — the navigation block and the SEO meta (description, canonical, og:*) are already in it, rendered once by `scripts/render_post.py`. Injecting them again is how the 2026-09-23 post ended up with every head tag twice. If `grep -c 'post-shell-v1'` on the file is 0, the writer skipped the shell: send it back to render rather than patching the head by hand.
2. Copy yield_curve.png into the repo as assets/yield_curve_[YYYY-MM-DD].png (**the post references this file** via `../assets/yield_curve_[DATE].png` — it is not embedded, so this copy is required for the chart to render), then promote the writer's macro book:
   - `macro_next.json` → `data/macro.json`
   Tomorrow's Actions run judges today's regime and triggers against this file. Publishing without promoting it leaves the macro book frozen — and because macro.json also carries `last_seen`, a missed promotion makes every indicator read as newly released tomorrow, which would hand the writer a free regime change.
3. **에디터 노트 (있는 날만)** — if `notes/[YYYY-MM-DD].md` exists in the repo clone, run `python3 scripts/apply_note.py posts/[YYYY-MM-DD].html` from the repo root. That file is the publisher's own view, written by hand before the run; the script drops it in verbatim after the judgment section (「시장 판단 및 전략」; older posts 「전략 코멘트」). If it exits 0 (the note was applied) and STEP 2.7 ran, run `python3 scripts/prepub_review.py seal --dir "$PREPUB_DIR" --html posts/[YYYY-MM-DD].html --why note`. **Never write, edit, polish, or fact-check that text, and never author the section yourself** — a note the publisher did not write is worse than no note. The script is a no-op (exit 1, page untouched) when the file is missing, empty, or still the unedited template, so it is safe to run unconditionally. Most days there is no note and no section.
4. Update posts.json and merge sitemap.xml in one command — **merge, never regenerate** (regenerating from posts.json wiped the weekly·KR·thesis·news URLs every morning):
   `python3 scripts/update_archives.py --root . --kind daily --key [YYYY-MM-DD] --title "[TITLE]" --headline "[HEADLINE]"` — same-date entry is replaced, never duplicated.
   **STEP 2.6 이 돌았으면**(`close: on`) 아래 커밋 명령을 한 줄로 돌리지 말고 `.claude/STYLE_CLOSE.md` B 의 순서(add → verify → staged-scan → commit → push 전 verify → push → push 뒤 verify)로 나눠 돈다 — 검사가 exit 0 이 아니면 커밋·push 하지 않는다.
5. **최종 검증 기록 (2026-11-08)** — STEP 0 의 커밋 직전 가드(pull·중복 확인·유동성 재검사)를 먼저 하고, **실제로 올릴 파일**(노트까지 붙은 `posts/[DATE].html`)로:
   **먼저 발행 전 검사 기록**: `python3 scripts/prepub_review.py record --dir "$PREPUB_DIR" --html posts/[DATE].html --section us --date [DATE]`(PREPUB_REVIEW §1-4) — exit 10 이면 PREPUB_REVIEW §5 로 세우고 끝낸다. 아래 exit 1 의 수리처럼 작성자가 글을 다시 고쳤으면 PREPUB_REVIEW §2 대로 받아들인 지적을 그 판에서 다시 대조해 `facts-done` 을 다시 찍은 뒤 이 기록부터 다시 한다.
   `python3 scripts/run_gates.py record --market us --date [DATE] --html posts/[DATE].html --datadir <workspace> --repo . --tg <workspace>/telegram.json --cycle <CYCLE_ID> --first-html <workspace>/numsrc_first.html --out verification/us/[DATE].json`
   - exit 0 → 6. **기록한 뒤에는 글을 고치지 않는다** — 고쳤으면 record 를 다시 돈다.
   - exit 1(필수 검사 실패·판정 불가) → 찍힌 위반을 writer 에게 넘겨 고치고 STEP 2 게이트 → STEP 3 1-4 → record. 최대 2회, 그래도 1이면 **커밋하지 않고** `run_lock.sh release`, PushNotification 으로 막은 검사기와 함께 중단. **편집자 노트는 고치지 않는다** — 노트 때문에 막혔으면(출력의 「노트를 뺀 사본」 줄) 고치지 말고 중단·보고. `close: on` 이면 고쳐 쓰지 않고 STYLE_CLOSE 의 pre 판(이 발행 건에서 게이트를 지난 판)으로 STEP 3 1-4 를 다시 하고 record — 그 판도 1이면 중단.
   - exit 4(검사는 다 돌았고 발행 가능, **레포 안 기록 저장만** 실패) → 찍힌 `fallback_record=<경로>`(레포 밖 같은 기록)를 적어 두고 발행한다. 아래 verify 에 `--record-file <그 경로>` 를 붙인다 — 기록이 레포에 없어도 글·검사 코드·원장·입력이 바뀌면 막는다. 알림에 「검증 기록 없음 — 저장 실패」(2026-11-22 까지 시험 운영).
   - exit 5(기록 도구 자체 오류, 또는 대체 기록도 못 남김) → 최종 판이 검사됐다는 근거가 없다. **커밋하지 않고** 잠금 해제, 알림에 「검증 도구 오류 — 발행 보류」와 오류 줄을 적고 중단(필수 검사를 못 돌린 것과 같다).
6. Commit and push to main — **뉴스·산업 브리프를 쓰기 전에** 이 커밋부터 올린다. 글과 기록이 **같은 커밋**에 든다. 명령을 `&&` 로 잇지 말고 한 줄씩 돌려 종료 코드를 본다:
   `git add -A` → `python3 scripts/run_gates.py verify --market us --date [DATE] --repo . --index --datadir <workspace> --tg <workspace>/telegram.json` — exit 0 이면 `git commit -m "Add [YYYY-MM-DD] brief"`. exit 1 이면 5 의 record → `git add -A` → verify 다시. **exit 4(기록 없음)는 5 의 record 가 4 였을 때만** 넘어간다 — 그때는 `--record-file <fallback_record 경로>` 를 붙여 0 이어야 commit. 그 밖의 4 는 record 부터 다시. **exit 2(git 을 읽지 못함)는 커밋하지 않고 중단**.
   **모든 `git push` 직전**(pull --rebase 뒤 포함) `python3 scripts/run_gates.py verify --market us --date [DATE] --repo . --rev HEAD --datadir <workspace> --tg <workspace>/telegram.json` — 밀어 올릴 커밋 안의 글·검사 코드와 지금 입력이 기록과 짝인지 본다. exit 0 → push. exit 1 → record → `git add -A` → `git commit --amend --no-edit` → 다시 verify. exit 4 → record 가 4 였을 때만, `--record-file <fallback_record 경로>` 를 붙여 0 이면 push. exit 2 → push 하지 않고 중단.
   If the push fails, continue with remaining steps and report the failure clearly in your final message and PushNotification.
   **브리프 push 가 성공하면 바로** `bash scripts/ci/run_lock.sh renew "$(cat /tmp/us-lock-key)" clear` — STEP 2.7 의 판정 표시를 뗀다(브리프가 나간 뒤에 세션이 죽어도 뉴스 이어 쓰기가 막히지 않게). exit 3 이면 STEP 3.5 를 하지 않는다.
   시황 브리프를 main에 올린 직후 `gh api -X POST repos/fdo2a/review-runner/actions/workflows/ja-cloud.yml/dispatches -f ref=main`을 한 번 실행한다. 일본어판 호출이 실패해도 한국어판은 다시 올리지 않는다. 예약 실행이 누락분을 처리하므로 다음 단계로 진행한다.

## STEP 3.5 — 뉴스·산업 브리프 (subagent: news-industry-writer) — 브리프를 발행한 **뒤에**

정규 실행에서는 `config/regular_roles.json`의 `us-news`를 확인한다. true이면 `.claude/REGULAR_DELIVERY.md`를 읽고 그 문서의 작성·검토·발행 절차를 우선한다. false이면 기존 절차를 따른다. 설정을 읽지 못하면 중단한다. 늦은 글과 수동 복구는 기존 절차를 유지한다.

2026-09-26 사용자 지시 「오늘의 뉴스, 메모리/DRAM, AI 인프라, MLCC…를 시황 레포트에서 제외시킨 뒤, 새로운 글을 하나 더 만드는 방향으로」. **같은 날, 같은 입력으로 쓰는 둘째 글이다** — 새로 수집하거나 웹서치하지 않는다.

**시황 브리프가 먼저다 — 순서로 지킨다.** 이 단계는 STEP 3 에서 브리프를 **커밋·푸시한 다음에** 시작한다. 2026-09-26 에는 9/25 브리프가 게이트를 다 통과하고도, 발행이 이 단계 뒤에 있었던 탓에 뉴스 글을 고치다 5시간 한도에 걸려 함께 사라졌다. 이 글이 게이트를 끝내 못 넘으면 이 글만 빼고 최종 보고·알림에 사유를 적는다.

0. **멱등 가드** — `news/[DATE].html` 이 이미 커밋돼 있으면 이 단계를 건너뛴다.
0-1. **쟁점 분석 결과 가져오기**(2026-10-21) — `python3 scripts/contested_ready.py --market us --date [DATE] --out <workspace>/contested.json`. 결과는 Mac 의 로컬 러너가 만들어 푸시한다 — **루틴은 기다리지도 수집하지도 않는다.** 마지막 줄 `contested: …` 를 최종 보고에 옮긴다.
0-2. **텔레그램 입력**(2026-11-12) — `python3 scripts/tg_news.py input --market us --date [DATE] --repo . --news <workspace>/news/[DATE].json --out <workspace>/telegram_news.json`. 브리프 **발행 커밋**의 텔레그램 파일에 뉴스 글용 표시(`news_use`)를 달아 꺼낸다 — 같은 런이든 재개든 이 명령 하나다(워크스페이스의 `telegram.json` 을 넘기지 않는다). `--news` 는 **이 단계의 작성자와 `check_news.py` 가 쓰는 바로 그 파일**이다. 마지막 줄 `tg-news: …` 를 최종 보고에 옮긴다. **그 줄이 `tg-news: 쓸 수 있는 …` 일 때만** `<workspace>/telegram_news.json` 경로를 작성자 프롬프트에 적는다. `none`·`error` 면 「텔레그램 없음」이라고 적는다 — 이 글을 막지 않는다. 종료 코드 1(옛 출력 파일을 못 지움)이면 그 파일이 남아 있다: 「텔레그램 없음」으로 하고, 아래 `check_telegram.py` 의 `--tg` 에는 그 파일 대신 없는 경로(`<workspace>/telegram_news.json.none`)를 준다.
1. Agent 도구로 subagent_type `news-industry-writer` 를 `model: "opus"` 로 동기 실행한다(없으면 general-purpose 에 `.claude/agents/news-industry-writer.md` 를 읽으라고 경로를 주어 `model: "opus"` 로 — STEP 1 의 「작성자 모델」). 프롬프트: 기준일, 워크스페이스 경로, 입력 — `market_data.json`(`memory`·`ai_infra`·`mlcc`·`price_context`), `news/[DATE].json`(없으면 없다고), `research_notes.md` ③·④ 절, `telegram_news.json`(0-2 에서 생겼으면 경로, 아니면 「텔레그램 없음」). 산출물: `news_industry_[DATE].html`(`.body.html`+`.meta.json` 을 `render_post.py --market news` 로 합친 것). **쟁점 분석은 작성자가 쓰지 않는다** — 작성자는 표식 한 줄만 두고, 다음 명령이 그 자리를 채운다: `python3 scripts/render_contested.py --html news_industry_[DATE].html --json <workspace>/contested.json --market us --date [DATE]`. 결과가 `ok` 면 섹션, 확정된 none 이면 지우고, 아직 없거나 재시도 중이면 자리표시(`<!--contested-pending-->`)를 남긴다 — 로컬 러너가 발행 뒤에 채운다.
2. **게이트** — 처음 돌리기 전에 한 번 `cp news_industry_[DATE].html <workspace>/numsrc_first_news.html`(숫자 출처 검사의 첫 판, 다시 덮지 않는다). 작성자가 돌린 것을 레포 클론에서 다시 돌린다. 실패하면 출력을 그대로 넘겨 위반 문단만 고치게 한다(두 번 연속 같은 위반이면 STEP 1 의 「작성자 모델」 규칙대로). **쟁점 분석 섹션은 고치지 않는다** — 그 섹션 때문에 게이트(`check_style`·`check_readability` 포함)가 막히면 `render_contested.py … --omit gate_failed` 로 섹션을 빼고 게이트를 다시 돌린 뒤 최종 보고에 적는다.
   ```bash
   python3 scripts/apply_readability.py news_industry_[DATE].html
   python3 scripts/apply_colors.py news_industry_[DATE].html
   python3 scripts/check_news.py --html news_industry_[DATE].html --datadir <workspace> --date [DATE]
   python3 scripts/check_telegram.py --html news_industry_[DATE].html --tg <workspace>/telegram_news.json --news <workspace>/news/[DATE].json --date [DATE] --layout news
   python3 scripts/check_contested.py --html news_industry_[DATE].html --json <workspace>/contested.json --market us --date [DATE]
   python3 scripts/check_readability.py --strict --no-inline-images news_industry_[DATE].html
   python3 scripts/check_style.py news_industry_[DATE].html
   grep -c '확인필요' news_industry_[DATE].html     # 0
   ```
   `check_news.py` 에는 **`--date [DATE]` 를 반드시 준다** — 없으면 최신 파일을 집어 어제 수집분이 오늘의 근거가 된다. `summary_ko` 가 있는 갈래 기사가 하나라도 있으면 「오늘의 뉴스」는 의무다. 하나도 없으면 섹션 없이 발행하되 **최종 보고에 사유(`summary_note`)를 적는다.** **루틴에서 기사 본문을 다시 받지 않는다**(클라우드는 CNBC·Yahoo 에 403).
2-1. **텔레그램 섹션 — 실패 처리와 다시 읽기**(2026-11-12) — `check_telegram.py … --layout news` 가 실패하면 출력을 작성자에게 넘겨 지목된 표식·잇는 말만 고치게 한다(최대 2회 — 메시지가 고치는 법을 말한다). 그래도 실패하면 `python3 scripts/tg_news.py strip --html news_industry_[DATE].html` 로 「증권사 견해·시장 의견」 섹션만 빼고 **같은 `<workspace>/telegram_news.json` 로 위 게이트를 전부 다시** 돌린다. 섹션을 빼고도 「표식 밖 문장이 텔레그램 요약과 겹친다」가 남으면 그 문장을 작성자가 지운다 — 그래도 안 되면 이 글은 내지 않는다. 섹션을 뺐으면 최종 보고에 적는다.
   **다시 읽기는 2-2(발행 전 검토) 앞의 마지막 일이다**(2-2 에서 고쳤으면 한 번 더). 게이트를 전부 통과한 최종판에서 `check_telegram.py` 가 찍은 것을 오케스트레이터가 직접 읽는다(작성자에게 맡기지 않는다). **① 문단**(글 순서 그대로 — `[id]` 뒤가 그 항목의 문장, 나머지가 잇는 말): 문장마다 누구의 말로 읽히는지(이름·「같은 보도는」·「시장에서는」이 어디까지 가리키는지, 앞 문장 안에 다른 화자가 나올 때), 「반면」 같은 관계어가 맞는지, 잇는 말이 요약에 없는 사실·평가·전망을 말하지 않는지. 「경고: … 띄어 쓴 이름처럼 보이는 글자」 줄이 있으면 그 잇는 말이 매체·증권사·연구원을 가리키는지 보고, 가리키면 지운다. **② 항목별 `문장 / 요약` 쌍**: 뜻이 같은지, 요약에 없는 평가·날짜·기간을 덧붙이지 않았는지(`날짜:` 줄이 찍힌 항목은 표기만 바꾼 것인지 본다). 틀린 것은 고쳐 쓰지 않고 지운다 — 틀린 항목은 그 `<span data-tg>` 와 앞뒤에 붙은 잇는 말을 같이, 틀린 잇는 말은 그것만. 지운 자리 뒤의 표식이 「같은 보도는」「한 연구원은」으로 시작하고 있었으면 게이트가 이름 누락으로 잡는다 — 그 표식에 이름을 직접 단다(이것만은 고쳐 쓴다). 그렇게 해도 문단이 말이 안 되면(관계어만 남는다, 여는 말이 가리킬 것이 없다) 그 `<p>` 를 통째로 지운다. 표식이 하나도 안 남으면 `strip`. 지운 뒤 게이트 전부 → 다시 읽기. 읽은 뒤에는 2-2 로 간다 — 2-2 가 판정을 마친(`facts-done`) 판이 올라갈 판이고, 그 뒤 글이 바뀌면 2-2 의 대조를 다시 한다. 이 글은 발행 뒤 자동 검토 대상이 아니라 화자 귀속의 뜻 확인은 이 읽기가 맡는다.
2-2. **발행 전 codex 검토**(2026-11-28) — `.claude/PREPUB_REVIEW.md` §6(섹션 `us-news`, 근거 커밋 = 브리프 발행 커밋, 늦은 글은 C). **검토를 끝내지 못하면 이 글을 내지 않는다** — §6 의 세우기로 이 글만 세우고 STEP 4 로 간다. 받아들인 수정 뒤에는 위 2 의 게이트 전부 → 2-1 다시 읽기 → §6 의 `check-fixes` → `facts-done`.
3. **윤문은 이 글에 하지 않는다** — 뉴스 블록은 `summary_ko` 에 묶여 있어(유사도 게이트) 윤문이 걸리고, 산업 세 섹션은 짧다. 발행 뒤 codex 문체 수정도 `posts/` 일간만 본다. 문체 검사(`check_style`)는 위에서 돈다. **번역투는 작성자가 마감에서 고친다**(2026-10-22, 기사 요약·제목은 대상 밖) — 게이트를 다 통과한 판으로 `python3 scripts/scan_translationese.py news_industry_[DATE].html | tail -1` 을 돌려 남은 개수를 최종 보고에 옮긴다.
4. **발행 (이 글만의 커밋)** — `news_industry_[DATE].html` 을 `news/[YYYY-MM-DD].html` 로 복사하고(주입 없음, `post-shell-v1` 확인은 STEP 3-1 과 같다) `python3 scripts/update_archives.py --root . --kind news --key [YYYY-MM-DD] --title "[meta.json 의 title 에서 「 | DATE」 를 뗀 것]" --headline "[그 글의 h1]"`.
   **발행 전 검사 기록(2026-11-28)** — `python3 scripts/prepub_review.py record --dir "$NEWS_PREPUB_DIR" --html news/[DATE].html --section us-news --date [DATE]`(PREPUB_REVIEW §6). 결과가 세우기면 §6 의 세우기로 이 글만 세운다. 요약을 고친 날만 그다음 `cp <workspace>/news/[DATE].json data/news/[DATE].json`.
   **발행 전 기록(2026-11-20)** — 실제로 올릴 `news/[DATE].html` 로 `python3 scripts/run_gates.py record --market us-news --date [DATE] --html news/[DATE].html --datadir <workspace> --repo . --tg <workspace>/telegram_news.json --contested <workspace>/contested.json --first-html <workspace>/numsrc_first_news.html --out verification/us-news/[DATE].json`(텔레그램이 없는 날 `--tg` 는 위 2 의 없는 경로). 목록은 위 2 의 검사기와 숫자 출처 검사(참고)다. exit 0 → 다음. exit 1 → 위 2 의 고리로 돌아가고(글을 고쳤으면 2-2 의 대조·`facts-done` 을 다시 하고 위 검사 기록부터), 끝내 1 이면 이 글을 내지 않는다(이 글만 빼고 보고). exit 4 → `fallback_record` 를 적고 아래 verify 에 `--record-file`. exit 5 → 이 글을 내지 않는다.
   그리고 `git add news/ news.json sitemap.xml verification/us-news/ reviews/prepublish/us-news/`(요약을 고친 날은 `data/news/[DATE].json` 도 — 그 뒤 `cmp <workspace>/news/[DATE].json data/news/[DATE].json` 이 다르면 커밋하지 않고 §6 의 세우기) → `python3 scripts/run_gates.py verify --market us-news --date [DATE] --repo . --index --datadir <workspace> --tg <workspace>/telegram_news.json --contested <workspace>/contested.json` 이 exit 0 일 때만 `git commit -m "Add [YYYY-MM-DD] news-industry brief"`. push 직전마다(거절 뒤 `git pull --rebase` 포함) 같은 verify 를 `--rev HEAD` 로 — exit 0 이면 `git push`, 1 이면 record → add → `git commit --amend --no-edit` → 다시 verify, 2 면 push 하지 않고 보고.
   뉴스·산업 브리프를 main에 올린 직후 `gh api -X POST repos/fdo2a/review-runner/actions/workflows/ja-cloud.yml/dispatches -f ref=main`을 한 번 실행한다. 일본어판 호출이 실패해도 한국어판은 다시 올리지 않는다. 예약 실행이 누락분을 처리하므로 다음 단계로 진행한다.

## STEP 4 — Notify

Send a PushNotification with the headline and the blog post URL, a `검증 기록:` line (record 의 「판정 … · 발행 …」 줄, 없으면 「검증 기록 없음 — 사유」), plus the 뉴스·산업 브리프 URL (`https://fdo2a.github.io/news/[DATE].html`) or why it was not published (mention any failures), and the `발행 전 검토(뉴스) — …` line (PREPUB_REVIEW §6). 쟁점 분석은 `contested: …` 한 줄(실렸으면 주제, 아니면 상태·사유)을 붙인다. 뉴스 글의 텔레그램은 `tg-news: …` 한 줄과 실은 건수(섹션을 뺐으면 그 사유).

**발행 채널은 블로그 하나뿐이다 (2026-08-18 사용자 지시로 Notion 발행 중지).** Do NOT publish to Notion, do NOT generate a PDF, do NOT use SendUserFile, and do NOT send email. If a Notion connector is available in the session, leave it alone — its presence is not an instruction to use it.

## STEP 5 — 발행 후 자동 검토·정정

최초 push 성공 뒤 로컬 러너가 Codex 검토와 Claude 정정·재게시를 이어받는다.
절차는 `.claude/REVIEW_GATE.md`의 「US·KR 무인 정정」을 따른다.
클라우드 루틴은 Codex 검토를 완료했다고 보고하지 말고 최초 발행과 사후 검토 대기를 구분한다.
이미 발행된 글의 재작성 금지 가드는 그대로 유지한다. 정정은 로컬 러너가 맡는다.

## RULES
- All prices/% changes in the published report MUST come from market_data.json / intraday.json; macro indicator values from research_notes.md. **Exception: the 「트렌드 유닛 점검」 block and its `data-fund` paragraphs take figures from the same day's `fund_board.json`** (the reference ETFs are not in market_data.json). **Exception: §9's baselines, decompositions and how-much-is-priced values take figures from the same day's `macro_lens.json`** (`ml:` slots; the `macro_lens_tables.html` fragments go in verbatim) — see the writer spec 「섹션 9」. 수치 창작 절대 금지.
- **완성본만 발행 (2026-07-14 사용자 지시)**: 핵심 표(지수·섹터·채권·FX·원자재; 뉴스·산업 브리프는 메모리·AI 인프라)에 누락 항목이 있는 채로 발행 금지 — 메모리·AI 인프라가 비면 뉴스·산업 브리프만 싣지 않고 시황 브리프는 발행한다. 완성 불가 시 발행하지 말고 PushNotification으로 누락 내역을 보고할 것. 웹 리서치로 대체 수집한 시세는 발행 전 반드시 복수 출처 교차 확인 — 단일 검색 결과 수치는 신뢰하지 않는다 (7/13호에서 FX 방향·유가 등락률 오류 발생 전례).
- **발행본에 [확인필요] 금지 (STEP 2 게이트).** 미확인 항목은 끝까지 확인하거나 삭제·재구성.
- Web findings attributed to sources. Clear, natural report prose (근거와 판단이 분명한 자연스러운 보고서 문체).
- **「buy-side」 금지 (2026-08-22 사용자 지시)** — 발행본 어디에도 쓰지 않는다. 판단 섹션 헤더는 「시장 판단 및 전략」(2026-12-07 전 글은 「전략 코멘트」), 해석 박스는 「전략 해석」. `scripts/check_macro.py` 게이트가 차단한다.
- Final message: blog (GitHub Pages) delivery status, which subagents ran (or which fallback was used), and any failures.

## 늦은 글 — 재시도 루틴의 `LATE <D>` (2026-11-27)

`routine_due.py us` 는 현재 세션이 DONE·HOLD 일 때만 지난 5거래일의 빠진 세션 하나를 `LATE <D>` 로 낸다(11/24 처럼 세웠다 풀린 글). **지난 세션 D 를 그날 자료로 쓴다 — 입력은 기준 커밋 C 하나에서만.** 아래에 적은 것만 바꾸고 나머지(작성자·게이트·STEP 2.5·2.7·record·verify·잠금 갱신·커밋 직전 가드)는 위 절차 그대로, `[DATE]` = D. 설계: `../plans/attachments/2026-11-17-prepub-all/auto_resume_design_v2.md` §2.2(로컬).

1. **잠금 (STEP 0 의 0 대신)** — 세션은 D 로 고정한다(다시 계산하지 않는다):
   ```bash
   bash scripts/ci/run_lock.sh key us --session <D> > /tmp/us-lock-key && cat /tmp/us-lock-key
   bash scripts/ci/run_lock.sh acquire "$(cat /tmp/us-lock-key)" 120
   ```
   exit 처리와 그 뒤 모든 잠금 명령은 STEP 0 의 0 그대로다.
2. **작업 공간 (STEP 0 의 0-1·1-3 대신)** — 수집·재수집·`gh workflow run` 을 하지 않는다. `git pull` 뒤 `python3 scripts/ci/late_workspace.py --date <D> --out <workspace> > /tmp/us-late-commit` — C(그 파일의 한 줄, 이후 `$(cat /tmp/us-late-commit)`)의 `data/` 전체(수집 장부 포함 — 해시가 그대로 맞는다)가 `<workspace>` 에 풀린다. exit 0 이 아니면 잠금을 풀고 출력 줄을 PushNotification 으로 보내고 끝낸다. 멱등 가드: `posts/<D>.html`·`news/<D>.html` 이 둘 다 원격에 있으면 already published(잠금을 푼다). 브리프만 있으면 STEP 3.5 만 하되 입력은 브리프 발행 커밋이 아니라 이 작업 공간이다. 데이터 신선도 판정은 `<workspace>/market_data.json` 의 `report_date == D`·`complete` 로 한다.
3. **STEP 1** — 웹 리서치를 하지 않는다(D 뒤의 일이 섞인다). 수집 담당에게: 「늦은 글. 수집·자료 복사·WebSearch·WebFetch 금지, 레포 `data/` 는 읽지 않는다. `research_notes.md` 만 `<workspace>` 의 `news/<D>.json`·`telegram/<D>.json`·`econ_indicators.json`·`releases/`·`fed/` 로 쓰고, 웹으로만 채울 칸은 「늦은 글 — 웹 리서치 없음」으로 둔다」. 민간 설문은 C 판의 표와 보존된 원문 근거만 사용한다. 당시 자료가 없으면 세부 판단을 쓰지 않는다. 돌아오면 장부 다시 맞추기 대신 `late_workspace.py` 를 같은 인자로 한 번 더 돌려 C 판으로 덮는다(출력이 `/tmp/us-late-commit` 과 같아야 한다 — 다르면 중단). 직전 발행본 요약(`prev_post_digest.py --date <D>`)은 그대로.
4. **연구 원장 — cycle 한 줄만** (RESEARCH_WORKFLOW 의 증거·가설·복기 기록 대신):
   ```bash
   python3 scripts/research_ledger.py late-cycle --root research/us --market us --date <D> --out <workspace>/late_cycle.json
   python3 scripts/research_ledger.py append --input <workspace>/late_cycle.json --root research/us
   ```
   cycle ID 는 `us-<D>-late-cycle`, 그날 열려 있던 가설이 전부 unresolved 다(원장 검증이 D 기준으로 대조한다 — `check_research` 는 그대로). late-cycle 이 실패하면(그날 기록이 이미 있다) 잠금을 풀고 보고한다. 작성자에게는 cycle ID 와 unresolved 목록, `research_ledger.py summary --root research/us --market us --start <D> --end <D> --as-of "$(git log -1 --format=%cI "$(cat /tmp/us-late-commit)")"` 출력을 넘긴다 — 가설마다 새 판단 없이 짧게 이어 쓴다.
5. **STEP 2** — 작성자 프롬프트에 「`data/…` 로 적힌 경로는 전부 `<workspace>/…` 로 읽는다. 레포의 `data/` 는 읽지 않는다. 웹 검색 하지 않는다」와 「meta.json 에 `"late": true, "published": "<오늘 KST YYYY-MM-DD>"`」를 넣는다(셸이 「늦게 올린 글」 한 줄을 단다). 텔레그램 스냅샷은 `C=$(git -C <repo> rev-parse --verify HEAD)` 대신 `C=$(cat /tmp/us-late-commit)` 로 한다(이하 같다).
6. **STEP 2.7** — PREPUB_REVIEW 의 submit 에 `--data-commit "$(cat /tmp/us-late-commit)"` 를 붙인다(검토기가 C 에서 근거를 꺼낸다).
7. **STEP 3** — `macro_next.json` → `data/macro.json` 승격을 하지 않는다(`macro_next.json` 은 게이트용으로만 쓴다). 커밋 전에 `git diff --cached --name-only` 가 `posts/<D>.html`·`assets/yield_curve_<D>.png`·`posts.json`·`sitemap.xml`·`verification/us/<D>.json`·`reviews/prepublish/us/<D>.json`·`research/us/ledger.jsonl` 밖을 담으면(11/25 발행 커밋 cb666b55 의 경로에서 `data/macro.json`·`research/us/evidence/` 를 뺀 것) 커밋하지 말고 잠금을 풀고(`release`) 그 경로를 PushNotification 으로 보고한다. 목록은 `update_archives.py` 가 날짜 순으로 끼운다. 유동성 재검사는 그대로(HEAD 의 다른 날짜 글과 대조 — 이후 글이 실은 회차는 다시 싣지 않는다).
8. **STEP 3.5** — 그대로(쟁점 분석은 main 의 `data/contested/us/<D>.json`). 작성자 meta 에 5 의 두 키. 2-2 의 submit 은 `--data-commit "$(cat /tmp/us-late-commit)"`(PREPUB_REVIEW §6). 0-2 뒤에 `P=$(git log -1 --diff-filter=A --format=%H -- "posts/<D>.html")` 로 `git rev-parse --verify -q "$P:data/telegram/<D>.json"` 와 `git rev-parse --verify -q "$(cat /tmp/us-late-commit):data/telegram/<D>.json"` 의 출력이 다르면(둘 다 없으면 둘 다 빈 줄 — 같다) 이 글을 내지 않고 보고한다.
9. **STEP 4** — 알림 첫 줄에 「늦은 글 <D>」.
