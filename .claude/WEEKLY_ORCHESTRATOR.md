# 주간 정리 파이프라인 (토요일 15:00 KST)

> 2026-09-26: 12:00 → 15:00. US 일간(08:30)이 5시간 한도를 태운 날 같은 창에서 0초 만에 죽었다 — 창을 뗐다.

US·KR 주간 2편을 발행한다. 웹 검색은 하지 않는다. **KR 은 그 주 발행본의 총정리**, **US 는 인사이트 형식**(2026-09-26 — 발행본 + 주간 스냅샷으로 계산한 진단, STEP 4). 시세는 다시 받지 않는다 — 표 끝값은 집계, 진단은 스냅샷에서 온다.

**편집 계약:** 준비 단계에서 `.claude/DESK_REPORT.md`를 읽고 writer에게 경로를 전달한다. 기간 시황과 성과표를 유지하면서 현재 판단의 함의·기대와 결과의 차이·다음 확인 조건을 연결한다. 주간은 중요한 질문의 심화다. 작성 전후 그 문서의 Editorial acceptance를 적용하고 기존 연구·수치·문체 검사를 모두 수행한다.

## STEP 0 — 준비와 기간 키

레포(`fdo2a/fdo2a.github.io`)를 클론하고 워크스페이스로 삼는다.

```bash
python3 -c "import sys,json;sys.path.insert(0,'scripts');from us.period import week_key;print(week_key(json.load(open('data/market_data.json'))['report_date']))"
```

이 값이 `<KEY>`(예: `2026-W35`)다. **날짜 산술로 도출하지 않는다** — 2026-07-13 중복 생성 직전까지 갔던 버그와 같은 부류다.

**선점 잠금과 부분 발행 이어받기**(2026-09-27 — 한도 뒤 재시도 루틴이 뜬다. 2026-11-19 부터는 Actions 재시도 관문이 토 18시-일 06시 KST 에 판정해 `DUE` 일 때만 깨우고, 일 05:30 KST 안전망이 한 번 더 있다). `bash scripts/ci/run_lock.sh acquire weekly-<KEY> 240` — exit 3 이면 다른 런이 작성 중이니 「locked by another run」만 보고하고 끝낸다(exit 4 도 진행하지 않는다). **exit 6 이면 발행 전 검토가 세운 주다**(2026-12-03) — 「held」만 보고하고 끝낸다(고친 코드 push 나 사람이 푼다, PREPUB_REVIEW §9). 잡았으면 `WD=$(python3 scripts/ci/routine_due.py week-friday <KEY>)` — 발행 전 검토의 날짜 칸(그 주 금요일)이다. **STEP 4·5 의 작성자를 부르기 직전과 돌아온 직후, STEP 6 커밋 직전에 `bash scripts/ci/run_lock.sh renew weekly-<KEY>`** 를 한다 — exit 3 이면 잠금을 잃은 것이니(갱신 없이 240분이 지나 재시도가 넘겨받았다) 커밋하지 않고 끝낸다. 쓰지 않고 끝나는 경로에서는 `release weekly-<KEY>` 로 풀고 끝낸다. **release 는 ref 를 지우지 않고 `released` 표시 커밋으로 바꾼다**(클라우드는 ref 삭제 push 를 거부한다 — 2026-10-20). release 가 **exit 4·5 면 잠금이 남아 재시도 루틴이 stale 까지 BUSY 로 막힌다** — 이 가드가 평소 알리지 않고 끝나는 경로라도 release 출력을 붙여 PushNotification 으로 보고한다. exit 0 은 풀렸거나 이미 남의 것이다.

**세 번 실패한 글의 복구** — 잠금 획득에 성공하고 출력에 `run_lock: repair`와 방금 잡은 이름이 함께 있으면 즉시 `.claude/REPORT_RECOVERY.md`를 읽고 그 회차에 적용한다. 진단에 따라 원인을 고친 뒤 이 문서의 검토와 발행을 마친다. 신호가 없으면 평소 절차를 따른다.

**먼저 데이터가 밀렸는지 본다** — 금요일 수집이 실패해 `report_date` 가 지난주에 머물면 지난주 키가 나와 아래 가드가 「already published」로 끝낸다. 그러니 가드보다 먼저 `python3 scripts/ci/routine_due.py week-key`(휴장일 달력으로 정한 이번 주 키)를 `<KEY>` 와 맞대고, **다르면** 발행하지 않고 그 사실을 PushNotification 으로 알린 뒤(잠금을 풀고) 끝낸다. 이번 주 집계가 아예 없어도 이것으로 잡힌다. 재시도 판정(`routine_due.py weekly`)은 달력으로 이번 주 키를 정하므로 계속 미발행으로 본다.

그다음:

- `weekly/<KEY>.html` 과 `kr/weekly/<KEY>.html` 이 **둘 다** 원격에 있으면 「already published」만 보고하고 끝낸다.
- **하나만 있으면 있는 쪽은 다시 만들지 않는다** — US 가 있으면 STEP 4 를, KR 이 있으면 STEP 5 를 건너뛰고, STEP 1·2·3 과 STEP 6 도 **남은 시장만** 본다(이미 나간 쪽 집계는 확인하지 않는다).
- STEP 6 커밋 직전에는 작업 중인 변경이 있으니 `pull` 하지 않고 `git fetch -q origin main` 을 먼저 하고 — **실패하면 확인할 수 없으니 커밋하지 않고 끝낸다** — 성공했을 때만 `git cat-file -e origin/main:<그 글 경로>` 로 확인한다. 그 사이 생긴 쪽은 커밋에서 뺀다. push 가 거절되면 `git pull --rebase` 하고, `weekly.json`·`kr/weekly.json`·`sitemap.xml` 충돌은 원격 판을 받은 뒤(`git checkout --ours <파일>` — rebase 중에는 `--ours` 가 upstream(원격)이다) STEP 6 의 `update_archives.py` 를 이 키로 다시 돌려 `git rebase --continue` 한다. 글 파일 자체가 충돌하면 다른 런이 발행한 것이니 `git rebase --abort` 하고 끝낸다.


**수동 복구 — 키를 손으로 준다(로컬 수동 실행 전용, 루틴은 쓰지 않는다).** 지난 2주 안의 빠진 주는 재시도 루틴이 맨 끝 「늦은 글」 절로 낸다 — 이 절은 그 창을 넘긴 주다. 세워져 있으면 `bash scripts/ci/run_lock.sh unhold weekly-<KEY>` 를 먼저 한다. 주 키가 넘어간 뒤(월 17:00 NY) 지난 주를 내야 할 때다 — 재시도 게이트가 `held` 로 빨갛게 끝났거나 STEP 1 이 WAIT 를 알린 주. `<KEY>` 를 그 주로 직접 정하고 위의 `report_date` 한 줄과 `week-key` 대조 **둘만** 건너뛴다. 잠금부터 나머지는 그대로이고 STEP 1 의 `weekly-ready <KEY>` 가 관문이다(뒤 단계는 모두 키·집계를 인자로 받는다). `WAIT` 가 「달력이 … 에서 끝난다」면 `data/market_holidays.json` 을 거래소 공지로 채워 **main 에 올린 뒤** 다시 한다(판정은 원격 판 달력을 먼저 읽는다). 「집계 끝 ≠ 마지막 거래일」이면 수집이 빠진 것이라 원장·집계를 먼저 고쳐야 한다 — 이 절차의 범위 밖이다.

## STEP 1 — 집계 파일 확인

```bash
python3 scripts/ci/routine_due.py weekly-ready <KEY>     # DONE <KEY> | READY <KEY> <남은 시장> | WAIT … | ERROR …
```

**첫 낱말이 `READY` 일 때만 진행한다.** 남은 시장마다 그 주 마지막 거래일(금요일에서 휴장 달력을 거슬러 올라간 날)의 세션이 닫혔고, 작업 트리의 집계(`data/weekly/<KEY>.json`·`kr/data/weekly/<KEY>.json`)가 `complete: true` 이며 `end_date` 가 바로 그 날인지 본다 — `complete` 만으로는 주 중간 집계도 통과한다(2026-11-19). 이후 단계의 「남은 시장」은 `READY` 가 적은 목록이다(STEP 0 에서 본 것과 다르면 이쪽을 따른다). `DONE` 이면 「already published」로 끝낸다.

`WAIT`·`ERROR` 면 그 줄을 **PushNotification으로 알리고 잠금을 풀고 중단한다.** 완성본만 발행한다 — 반쪽 집계로 낸 총정리는 나중에 정정할 방법이 없다. 집계를 손으로 고치거나 판정을 건너뛰지 않는다.

이 집계는 시세를 다시 받지 않는다. 일별 스냅샷 원장(`data/history/market.jsonl`·`kr/data/history/kr_market.jsonl`)을 굴린 것이라 **끝값이 그 기간 마지막 발행본의 종가와 같아야 한다.** 다르면 원장이 어긋난 것이니 발행하지 말고 알린다 — 2026-08-30에 시세를 다시 받던 집계가 10년물·금·원달러를 발행본과 다르게 실어 주간본을 회수했다.

## STEP 1-b — 주간 스냅샷 (작업 트리를 바꾸기 전에)

**US 글이 이미 원격에 있으면(STEP 0 의 부분 발행) 이 단계를 건너뛴다** — 스냅샷은 US 진단에만 쓰이고, KR 만 남은 재시도를 US 스냅샷이 막으면 안 된다.

**스냅샷은 루틴 안에서 받지 않는다**(2026-10-02 — 루틴 환경은 Yahoo·MOF·CFTC·FRED 모두 연결 실패, yfinance 없음). `collect-weekly-data.yml`(Actions)이 받아 `data/weekly_ext/<KEY>.json` 을 커밋하고, **그 파일의 주인은 그 워크플로 하나다** — 루틴은 읽기만 하고 발행 커밋에 넣지 않는다.

1. `python3 scripts/ci/snapshot_ready.py us --key <KEY> --end <END>` — `READY` 면 2·3 을 건너뛴다.
2. `STALE` 이면 워크플로를 띄운다: `N=wk-$(date +%s)-$RANDOM` → `gh workflow run collect-weekly-data.yml -f key=<KEY> -f end=<END> -f nonce=$N` → `/bin/sleep 15` → `RUN=$(gh run list --workflow=collect-weekly-data.yml --limit 20 --json databaseId,displayTitle --jq "[.[] | select(.displayTitle | endswith(\" $N\"))][0].databaseId")` — **nonce 로 집는다**(맨 `--limit 1` 은 다른 실행을 집을 수 있다). 비어 있으면 15초 뒤 한 번 더 찾는다. `gh` 가 없으면 KR_ORCHESTRATOR STEP 0 처럼 `mcp__github__actions_run_trigger`(같은 입력과 nonce)·`actions_list` 로 같은 일을 한다. 기다림은 `bash scripts/ci/wait_run.sh "$RUN"` 한 번(Bash 도구 timeout 600000) — exit 2(아직 도는 중)면 같은 명령을 한 번 더, 0·1·3 이면 그대로 3 으로 간다.
3. `git pull` 하고 1 을 다시 한다. **pull 이 집계를 바꿨을 수 있으니 STEP 1 을 통째로 다시 한다** — `weekly-ready <KEY>`(남은 시장은 이 출력에서 다시 정한다)와 끝값 대조 둘 다. 여전히 `STALE` 이면 발행하지 않고 그 이유(판정 출력)를 PushNotification 으로 알린 뒤 잠금을 풀고 끝낸다. `<END>` 는 집계의 `end_date` 다.

이 단계를 STEP 2·3 **앞에** 두는 이유: STEP 3 이 이력·스코어카드를 고친 뒤에는 `git pull` 이 작업 중 변경과 부딪친다.

## STEP 2 — 발행본 회수

```bash
python3 scripts/build_recap_source.py --posts-dir posts --listing posts.json \
  --start <START> --end <END> --span weekly --key <KEY> --out recap_us.json
python3 scripts/build_recap_source.py --posts-dir kr/posts --listing kr/posts.json \
  --start <START> --end <END> --span weekly --key <KEY> --out recap_kr.json
```

`<START>`·`<END>`는 집계 파일의 `start_date`·`end_date`다. **발행본이 0편이면 중단한다** — 총정리할 원본이 없다. 스크립트가 exit 1로 알린다.

`missing`에 남은 날이 있으면 그대로 진행하되 **그 사실을 본문에 밝힌다.**

## STEP 3 — 스코어카드

```bash
python3 scripts/build_scorecard.py --agg data/weekly/<KEY>.json --datadir data \
  --spans 4,12 --out data/period_scorecard.json
```

이력에 한 행이 append된다(`data/history/period_scorecard.jsonl`). 첫 몇 회차는 `rollup`이 `insufficient: true`로 나오는 것이 정상이다.

## 연구 복기 준비 — 작성자 호출 전

`.claude/RESEARCH_WORKFLOW.md`의 기간 복기를 수행한다. 시장별 `research/us`·`research/kr` 원장과 저장 증거만 사용한다. 집계의 START·END와 실제 검토 시각 AS_OF를 고정하고 `check_research.py render`로 요약을 만든다. 작성자는 생성된 section을 그대로 삽입하고, 가설 변화와 반증을 서술한다. 초기 원장이 비어 있으면 축적 전이라고 밝힌다.

아래 US 명령의 `<AS_OF>`는 같은 고정 시각이다. KR 실행에서는 모든 입력 경로와 `--research-root research/kr --market kr`를 함께 바꾼다. 발행 전 `check_research.py check`도 workflow대로 수행한다.

## 정규 주간의 작성자와 검토자

STEP 1을 통과한 시장마다 `config/weekly_roles.json`을 읽는다. `us-weekly` 또는 `kr-weekly`가 **true인 시장만** 아래 절차로 작성한다. 해당 시장의 STEP 4 또는 5에서 작성자 호출·대체 작성·직접 수정 지시를 건너뛴다. STEP 4-R 또는 5-R의 제출에는 반드시 `--reviewer codex`를 추가한다. false인 시장, 늦은 글과 수동 복구는 기존 절차를 따른다. 설정을 읽지 못하면 중단한다.

1. STEP 1-b와 2·3을 마치고, 미국은 진단까지 끝낸 뒤 진행한다. 그 시장의 순서가 됐을 때 실행한다. `KEY`는 STEP 0의 주차, `KIND`는 해당 설정 키다. `OUT`은 미국이면 `weekly_${KEY}.html`, 한국이면 `kr_weekly_${KEY}.html`이다. 처음 한 번만 `start`를 실행한다. 시장별로 별도 임시 폴더를 쓰고 STEP 6까지 그 경로를 보관한다.

   ```bash
   BASE=$(mktemp -d /tmp/weekly-author.XXXXXX)
   N="$BASE/candidate"
   python3 -m scripts.ci.weekly_delivery start "$KIND" "$KEY" "$N"
   python3 -m scripts.ci.weekly_delivery finish "$KIND" "$KEY" "$N"
   ```

   `finish`가 11이면 같은 폴더로 `finish`만 반복한다. 잠금은 호출할 때마다 갱신한다. 통신이 끊겨도 요청 파일이 있으면 같은 요청을 조회한다. 수신은 요청 뒤 60분 안에 마쳐야 한다. 수신한 파일의 스테이징·커밋 검증은 요청 뒤 3시간까지 허용한다. 종료 코드 12는 잠금 상실이다. 다른 예기치 않은 오류와 마찬가지로 전체 발행을 멈춘다. 10이면 해당 시장만 빼고 이유를 알린다. 어느 시장도 발행할 수 없고 별도 보류 기록도 없다면 `bash scripts/ci/run_lock.sh release "weekly-$KEY"`를 실행한다. 원고를 받지 못한 시장은 발행 기록을 만들지 않는다. 다른 작성자로 대체하지 않는다.

2. Codex가 작성·수정하고 별도 Codex 세션이 승인한 `$N/draft.html`을 `$OUT`에 복사한다. `$N/first.html`은 `${OUT%.html}.first.html`에 복사한다. 미국은 `$N/insight.json`을 `data/weekly_ext/$KEY.insight.json`에 복사한다. 이미 조립된 원고이므로 조립기를 다시 돌리지 않는다. 해당 시장의 연구 기준 시각을 `AS_OF=$(cat "$N/as_of.txt")`로 고정한다. 이 시각으로 연구 요약을 다시 만들고 해당 시장의 숫자·연구·기간·조판·문체 검사를 모두 수행한다. `cmp "$N/draft.html" "$OUT"`도 통과해야 한다. 집계를 다시 만들거나 원고를 고쳐야 하면 이번 판을 발행하지 않는다.
3. 추가 검토를 별도 Codex 세션에 제출하고 기다린다. 해결하지 못한 사실 지적이 있으면 원고를 수정하지 않고 그 시장만 STEP 6의 보류 절차로 보낸다. 기각한 지적은 검증한 근거를 기록한다. 통과하면 `facts-done`에서 반영 수는 0, 기각 수는 실제 건수로 적는다. 검토를 건너뛰거나 담당을 바꾸지 않는다.
4. STEP 6의 기록·목록·스테이징 뒤, 커밋 전에 통과한 각 시장에 대해 해당 시장의 `KIND`와 `N`으로 `python3 -m scripts.ci.weekly_delivery staged "$KIND" "$KEY" "$N"`을 실행한다. 한 번 커밋한 뒤 푸시 직전에 같은 인자로 `staged` 대신 `committed`를 실행한다. 하나라도 실패하면 이 커밋을 보내지 않는다. 원격 기준판의 자식 커밋만 일반 push한다. 이 경로에서는 STEP 0의 자동 rebase 재시도를 하지 않는다. 강제 push도 금지한다.
5. 응답 유실·거절 시 원격을 다시 읽고 시장별로 본문과 검토 기록을 커밋한 두 파일과 바이트 단위로 대조한다. 둘 다 같으면 그 시장은 완료다. 다른 판이 있거나 한쪽만 있으면 덮어쓰지 않고 알린다. 둘 다 없으면 잠금을 풀고 기존 재시도 절차에 맡긴다. 상대 시장에서 발행한 글은 다시 만들지 않는다. 설정을 false로 바꾸면 다음 정규 실행부터 기존 방식으로 돌아간다. 이미 올라간 글은 자동으로 되돌리지 않는다. 정정이 필요하면 글과 검토 기록을 함께 대조한다.

## STEP 4 — US 주간 인사이트

정규 주간에서 미국 설정이 true면 위 「정규 주간의 작성자와 검토자」가 우선한다.

**4-0. 진단.** 요약이 아니라 진단을 쓰는 형식이라(2026-09-26) STEP 1-b 의 스냅샷을 쓴다. 진단은 커밋된 파일만 읽는다(네트워크 없음).

```bash
python3 scripts/build_weekly_insight.py diag --key <KEY>
```

진단(`data/weekly_ext/<KEY>.insight.json`)은 발행 커밋에 넣는다(게이트 재현용). 스냅샷은 Actions 가 이미 커밋했다 — 넣지 않는다.

`period-report-writer` 서브에이전트를 `market=us, span=weekly`로 부른다(지시문 끝 「US 주간 인사이트」 절). 입력은 `recap_us.json`·`data/weekly/<KEY>.json`·`data/weekly_ext/<KEY>.insight.json`·`data/period_scorecard.json`·`data/history/*.jsonl`. 산출은 `weekly_<KEY>.body.html`·`weekly_<KEY>.meta.json`. 이어서 조립한다:

```bash
python3 scripts/build_weekly_insight.py assemble --key <KEY> \
  --body weekly_<KEY>.body.html --meta weekly_<KEY>.meta.json --out weekly_<KEY>.html
```

조립이 exit 1 이면 목록을 writer 에게 그대로 돌려준다. 조립은 meta.json 의 `next_events`(다음 주 표에 더할 발행본 예고 일정·걸린 판단)를 진단 파일에 실으니 **진단 파일은 조립 뒤의 판을 커밋한다** — 다시 `diag` 를 돌렸으면 조립도 다시 한다. 아래 US 게이트 명령에는 모두 `--insight data/weekly_ext/<KEY>.insight.json` 을 붙인다. 게이트의 `경고:` 줄(서술 분량·자금 이동 표현·일정표 누락)은 막지 않지만 writer 에게 함께 넘겨 한 번 고칠 기회를 준다.

**작성자 모델(2026-10-27)** — 작성자(`period-report-writer`)를 부르는 모든 Agent 호출 — 첫 작성, 게이트·조립 실패로 되돌려 고치기, general-purpose 폴백 — 에 `model: "opus"` 를 적는다. 에이전트 머리말에도 같은 값이 있지만 폴백에서는 머리말이 빠진다. 수집 담당 등 다른 서브에이전트는 모델을 적지 않는다(본체 모델 상속). **본체가 직접 쓰거나 고치는 모든 단계는 이 루틴의 모델이 Opus 일 때만 한다** — Agent 도구가 없을 때의 폴백, 작성자 타입이 없을 때의 직접 작성, 「같은 위반 두 번 → 오케스트레이터가 직접 고친다」. 본체가 Opus 가 아니면: 작성자 타입이 없으면 general-purpose 를 `model: "opus"` 로 부르고, 직접 고치는 대신 작성자를 `model: "opus"` 로 한 번 더 부르며, Agent 도구가 없거나 그래도 남으면 잠금을 풀고 중단을 보고한다 — 이 중단은 「중단은 completeness 실패뿐」의 예외다. 설계: `docs/superpowers/specs/2026-10-27-model-routing.md`.

**위임한 것은 다시 읽지 않는다.** 서브에이전트는 **동기**(`run_in_background: false`)로 부르고, 기다리는 동안 아무것도 열지 않는다. 에이전트 정의 파일(`.claude/agents/*.md`), 그 에이전트가 읽을 데이터 파일, 직전 발행본은 오케스트레이터가 읽지 않는다 — **경로만 넘기고**, 돌아온 산출물과 게이트 출력만 본다. 폴백으로 general-purpose 에이전트를 쓸 때도 정의 파일 본문을 붙여 넣지 말고 「이 파일을 먼저 Read 하라」고 경로를 준다. (2026-09-22 KR 실행이 에이전트를 백그라운드로 띄워 두고 지시문 35 KB·데이터 12개·직전 발행본을 다시 읽다가 5시간 한도로 죽었다.)

**숫자 칸(2026-12-01 「숫자는 코드가 채운다」 US 주간 — 스위치 `numsrc.WEEKLY_FILL_EFFECTIVE` 꺼짐).** 조립 직후, 발행 게이트 전에:

```bash
[ -e weekly_<KEY>.first.html ] || cp weekly_<KEY>.html weekly_<KEY>.first.html   # 첫 판 — 다시 조립해도 처음 판
python3 scripts/fill_numbers.py --market us-weekly --key <KEY> --html weekly_<KEY>.html --report weekly_<KEY>.fill_report.json
python3 scripts/check_number_sources.py --market us-weekly --key <KEY> --html weekly_<KEY>.html \
  --first weekly_<KEY>.first.html --removed weekly_<KEY>.removed.json
```

**꺼진 동안 이 둘은 막지 않는다** — 채우기는 글을 바꾸지 않고 0 으로 끝나고, 숫자 출처 검사는 집계·「켜면 막을 것」·「경고:」 줄만 낸다. exit 가 0 이 아니어도 출력을 최종 보고에 옮기고 다음 게이트로 간다(writer 에게 돌려주지 않는다). 켜는 커밋이 이 문단을 바꾼다 — 그 뒤에는 위반이 나오면 목록을 writer 에게 돌려주고 본문을 고쳐 **조립부터** 다시 한다(첫 판 복사는 건너뛴다, 채우기는 두 번 돌려도 같다). 지운 숫자와 **숫자를 둔 채 문장을 고쳐 쓴 숫자**는 `weekly_<KEY>.removed.json` 에 `[{number, sentence, reason}]` 로 적는다 — 삭제 추적은 문장 단위라 문장을 고치면 남은 숫자도 「문장 고쳐 씀」이다(검사 출력의 「removed 에 적을 것」 줄을 그대로 옮긴다). 칸은 본문에만 단다 — 제목·설명은 period_gate 몫.

**발행 게이트:**

```bash
python3 scripts/check_period.py --html weekly_<KEY>.html --agg data/weekly/<KEY>.json \
  --recap recap_us.json --scorecard data/period_scorecard.json --span weekly --research-root research/us --research-as-of <AS_OF> --market us \
  --insight data/weekly_ext/<KEY>.insight.json
```

위반이 나오면 **목록을 그대로 writer에게 돌려주고 다시 돌린다.** 게이트를 우회하지 않는다.

이어서 조판·문체 게이트를 일간과 동일하게 돌린다.

```bash
python3 scripts/apply_readability.py $(pwd)/weekly_<KEY>.html
python3 scripts/check_readability.py --strict $(pwd)/weekly_<KEY>.html
python3 scripts/check_style.py $(pwd)/weekly_<KEY>.html
```

**`check_weight.py`는 돌리지 않는다.** (US 인사이트의 무게중심은 `--insight` 가 대신 본다 — 이례적 움직임 언급.) 그 게이트는 일간의 섹션 제목(「주식」·「채권」·「매크로」)을 검사하는데, 총정리는 5섹션 구조라 그 잣대가 맞지 않는다. 기간용 무게중심 판정은 아직 없다(2026-08-30 codex 검토에서 확인).

**STEP 4-b — 윤문은 루틴에서 하지 않는다 (2026-10-01), 번역투는 작성자가 마감에서 고친다 (2026-10-22).** Claude 윤문(humanize-korean)은 부르지 않고, 발행 뒤 로컬 러너의 codex 문체 몫은 **2026-11-06 부터 지적만 남긴다**(`review_gate.STYLE_REWRITE`, 옛 수정 경로 러너 동작 `docs/superpowers/specs/2026-10-01-period-codex-style-pass.md`). 번역투는 writer 지시문의 「번역투 점검 — 마감의 첫 단계」가 고친다(`scripts/scan_translationese.py`) — 오케스트레이터는 대신 고치지 않는다. 위 게이트를 다 통과한 판으로 `python3 scripts/scan_translationese.py <html> | tail -1` 을 돌려 남은 개수를 최종 보고에 옮긴다(발행을 막지 않는다). 설계: `docs/superpowers/specs/2026-10-22-pre-publish-translationese.md`.

통과하면 아래 4-R 로 간다 — 글을 `weekly/<KEY>.html` 로 옮기는 것은 STEP 6 이다.

## STEP 4-R — US 발행 전 검토 (2026-12-03, PREPUB_REVIEW §1-3·§9)

검토를 끝내지 못한 글은 발행하지 않는다. 판정은 §2·§9 의 표대로 이 루틴이 한다(근거는 작업 공간의 같은 파일).

```bash
USW_DIR=$(mktemp -d /tmp/prepub-usw.XXXXXX)
python3 scripts/prepub_review.py submit --section us-weekly --date "$WD" --html weekly_<KEY>.html --out "$USW_DIR"
python3 scripts/prepub_review.py wait --dir "$USW_DIR" --minutes 9
python3 scripts/prepub_review.py split --review "$USW_DIR/review.md" --html weekly_<KEY>.html --section us-weekly --date "$WD" --out "$USW_DIR"
```

`wait` 는 exit 11 인 동안 되풀이하고 사이마다 `bash scripts/ci/run_lock.sh renew weekly-<KEY>`. 고칠 것이 있으면 §9 의 표대로(작성자 2번까지,
숫자 칸 규칙 그대로) 고치고 STEP 4 의 조립·숫자 칸·게이트를 그 순서로 다시 돈 뒤, 고칠 것이 없어도 판정을 마치면:

```bash
python3 scripts/prepub_review.py facts-done --dir "$USW_DIR" --html weekly_<KEY>.html --applied "$APPLIED" --rejected "$REJECTED"
```

**어느 명령이든 exit 10 이면 US 글은 「선 글」이다** — 부호(`split` 의 exit 10 은 `stale_html`, 수정·게이트 실패·「집계·코드」 지적은
`recovery_needed`, 그 밖은 없음)와 `$USW_DIR` 를 적어 두고 글을 옮기지 않은 채 STEP 5 로 간다. 여기서 `hold` 하지 않는다(STEP 6 이 발행 push 뒤에 한다).

## STEP 5 — KR 주간 정리

정규 주간에서 한국 설정이 true면 위 「정규 주간의 작성자와 검토자」가 우선한다.

STEP 4와 같되 `market=kr`, 입력 `recap_kr.json`·`kr/data/weekly/<KEY>.json`, 산출 `kr_weekly_<KEY>.html` → `kr/weekly/<KEY>.html`. 게이트도 같은 인자로 돈다. **STEP 4 의 「숫자 칸」 문단(us-weekly)은 KR 에 쓰지 않는다** — KR 은 아래 명령이다.

**숫자 칸(2026-12-03 「숫자는 코드가 채운다」 KR 주간 — 스위치 `numsrc.KR_WEEKLY_FILL_EFFECTIVE` 꺼짐).** writer 산출 직후, 발행 게이트 전에:

```bash
[ -e kr_weekly_<KEY>.first.html ] || cp kr_weekly_<KEY>.html kr_weekly_<KEY>.first.html   # 첫 판 — 고쳐 써도 처음 판
python3 scripts/fill_numbers.py --market kr-weekly --key <KEY> --html kr_weekly_<KEY>.html --report kr_weekly_<KEY>.fill_report.json
python3 scripts/check_number_sources.py --market kr-weekly --key <KEY> --html kr_weekly_<KEY>.html \
  --first kr_weekly_<KEY>.first.html --removed kr_weekly_<KEY>.removed.json
```

**꺼진 동안 이 둘은 막지 않는다** — STEP 4 의 같은 문단과 같다(채우기는 글을 바꾸지 않고 0, 숫자 출처 검사는 집계·「켜면 막을 것」·「경고:」 줄만 — exit 와 무관하게 출력을 최종 보고에 옮기고 다음 게이트로 간다). 칸은 본문에만 단다. `--removed` 는 꼭 작업 공간 경로로 준다(기본값이 `kr/data/removed.json` 이다).

**발행 게이트 `check_period.py --market kr` 는 스위치와 무관하게 집계 주간 등락을 지수 원장으로 검산한다**(2026-12-03, W42 발행본 사고). 「집계 주간 등락이 원장과 다르다」가 나오면 writer 에게 돌려주지 않는다 — `python3 scripts/kr/period.py --refinalize <KEY>` 로 집계를 다시 만들고(수집 없음, 그 주 `_sessions` + 지금 원장), **다시 만든 `kr/data/weekly/<KEY>.json` 을 발행 커밋에 넣는다**. 바뀐 지수 값이 본문·성과표·제목에 있으면 writer 에게 새 값으로 고치게 한 뒤 게이트를 처음부터 다시 돈다. 「원장을 읽지 못해」가 나오면 발행하지 않고 알린다.

## STEP 5-R — KR 발행 전 검토 (2026-12-03, PREPUB_REVIEW §9)

STEP 4-R 과 같다. 다시 만든 집계(`--refinalize`)는 그 판 그대로 근거에 실린다 — 손대지 않는다. KR 은 조립기가 없어 수정은 같은
작성자가 `kr_weekly_<KEY>.html` 의 그 문단만 고치고, 숫자 칸과 STEP 5 게이트를 다시 돈다.

```bash
KRW_DIR=$(mktemp -d /tmp/prepub-krw.XXXXXX)
python3 scripts/prepub_review.py submit --section kr-weekly --date "$WD" --html kr_weekly_<KEY>.html --out "$KRW_DIR"
python3 scripts/prepub_review.py wait --dir "$KRW_DIR" --minutes 9
python3 scripts/prepub_review.py split --review "$KRW_DIR/review.md" --html kr_weekly_<KEY>.html --section kr-weekly --date "$WD" --out "$KRW_DIR"
python3 scripts/prepub_review.py facts-done --dir "$KRW_DIR" --html kr_weekly_<KEY>.html --applied "$APPLIED" --rejected "$REJECTED"
```

exit 10 이면 KR 글이 「선 글」이다(부호와 `$KRW_DIR` 를 적어 둔다) — 옮기지 않고 STEP 6 으로 간다.

## STEP 6 — 목록·sitemap·커밋

**글 옮기기와 검토 기록은 목록보다 먼저다**(2026-12-03). 4-R·5-R 을 통과한 글마다 옮기고 기록한다 — `record` 가 exit 10 이면
옮긴 파일을 제자리로 되돌리고(`mv weekly/<KEY>.html weekly_<KEY>.html` — 세우기가 이 판을 자료로 올린다) 그 글도 「선 글」(부호 없음)이다. 아래 `update_archives.py` 는 기록이 exit 0 인 글만 부른다.

```bash
mv weekly_<KEY>.html weekly/<KEY>.html
python3 scripts/prepub_review.py record --dir "$USW_DIR" --html weekly/<KEY>.html --section us-weekly --date "$WD"
mv kr_weekly_<KEY>.html kr/weekly/<KEY>.html
python3 scripts/prepub_review.py record --dir "$KRW_DIR" --html kr/weekly/<KEY>.html --section kr-weekly --date "$WD"
```

**목록에는 주 키(2026-W39)가 아니라 날짜를 보인다**(`--label`, 2026-09-26 사용자 지시 — 「W39 라고 하면 언제인지 알 수 없다」). 제목(`<title>`)에도 주 키 대신 「2026년 9월 21일~25일」 꼴을 쓴다.

```bash
LABEL=$(python3 -c "import sys;sys.path.insert(0,'.');from scripts.common.datelabel import range_ko;import json;a=json.load(open('data/weekly/<KEY>.json'));print(range_ko(a['start_date'],a['end_date']))")
python3 scripts/update_archives.py --kind weekly --key <KEY> --title "<제목>" --headline "<헤드라인>" --label "$LABEL"
KLABEL=$(python3 -c "import sys;sys.path.insert(0,'.');from scripts.common.datelabel import range_ko;import json;a=json.load(open('kr/data/weekly/<KEY>.json'));print(range_ko(a['start_date'],a['end_date']))")
python3 scripts/update_archives.py --kind kr-weekly --key <KEY> --title "<제목>" --headline "<헤드라인>" --label "$KLABEL"
```

**통과한 글이 없으면 커밋하지 않는다.** 커밋은 경로로 적는다(`git add -A` 금지 — 선 글의 산출물이 실리지 않게):
US 가 나가면 `weekly/<KEY>.html weekly.json recap_us.json data/weekly_ext/<KEY>.insight.json reviews/prepublish/us-weekly/$WD.json`,
KR 이 나가면 `kr/weekly/<KEY>.html kr/weekly.json recap_kr.json kr/data/weekly/<KEY>.json reviews/prepublish/kr-weekly/$WD.json`
(집계는 STEP 5 가 다시 만들었을 때만 바뀐다), 어느 쪽이든 나가면 `sitemap.xml data/period_scorecard.json data/history/period_scorecard.jsonl`.
그다음 commit → push. push가 403이면 Claude GitHub App이 **Installed** 상태인지 확인한다(Authorized만으로는 안 된다).

**선 글은 push 가 끝난 뒤에 세운다**(PREPUB_REVIEW §5-2 — `hold --push` 뒤에는 이 클론에서 커밋하지 않는다). 선 글마다:

```bash
python3 scripts/prepub_review.py hold --dir "$USW_DIR" --section us-weekly --date "$WD" --state recovery_needed --html weekly_<KEY>.html --push
python3 scripts/prepub_review.py hold --dir "$KRW_DIR" --section kr-weekly --date "$WD" --state recovery_needed --html kr_weekly_<KEY>.html --push
```

`--state` 는 4-R·5-R 에서 적어 둔 부호를 쓰고 없으면 뺀다. 잠금은 **한 번**: 어느 줄이든 `lock=hold:<부호>` 면
`bash scripts/ci/run_lock.sh hold weekly-<KEY> <부호>`, 전부 `lock=release` 면 `bash scripts/ci/run_lock.sh release weekly-<KEY>`.
선 글이 없으면 평소대로 release. 알림은 PREPUB_REVIEW §9(`[US 주간 막힘]`·`[KR 주간 막힘]`).

## STEP 7 — 알림

PushNotification으로 2편의 URL을 보낸다.

---

**이 파이프라인이 하지 않는 것**: 웹 검색, 시세 수집, 에디터 노트, Notion 발행.

## 늦은 글 — 재시도 루틴의 `LATE <KEY>` (2026-12-03)

재시도 루틴 Step 1 의 `routine_due.py weekly` 줄이 `LATE <KEY> 미발행: …` 면 이 절로 온다 — 주 키가 넘어간 빠진 주(지난 2주)를
**그 주 자료로** 낸다. 위 STEP 을 그대로 밟되 바뀌는 것만:

1. **STEP 0** — `<KEY>` 는 그 줄에서 받는다. `report_date` 한 줄과 `week-key` 대조를 건너뛴다. 잠금·`WD`·「하나만 있으면」은 그대로.
2. **그 주 끝 판으로 갈아 놓기** — STEP 1 의 `READY` 뒤, STEP 1-b 앞에서. `<END_US>`·`<END_KR>` 는 두 집계의 `end_date`.

```bash
LW=$(mktemp -d /tmp/weekly-late.XXXXXX)
C=$(python3 scripts/ci/late_workspace.py find --date <END_US> --ref origin/main)
CK=$(python3 scripts/ci/late_workspace.py find --date <END_KR> --file kr/data/kr_market_data.json --ref origin/main)
python3 scripts/ci/late_workspace.py pin --commit "$C" --dir data > "$LW/pinned.txt"
python3 scripts/ci/late_workspace.py pin --commit "$CK" --dir kr/data >> "$LW/pinned.txt"
```

   날짜 없이 매일 덮어쓰는 파일(`data/calendar.json`·`kr/data/kr_flows.json` 등)만 그 주 끝 판이 된다 — 집계·일간 글·원장처럼
   이름에 키·날짜가 있거나 `history/` 아래인 파일은 HEAD 판이 정본이다. `find` 가 exit 1·2 면 잠금을 풀고 보고하고 끝낸다.
3. **STEP 1-b** — 스냅샷이 `STALE` 이면 워크플로를 띄우지 않고 잠금을 풀고 보고한다.
4. **AS_OF** — 연구 복기의 `<AS_OF>` 는 오늘이 아니라 그 주 본 런 시각 `<WD 다음 날>T15:00:00+09:00` 이다(뒤 주의 기록이 섞이지 않게).
   `summary`·`render`·`check_period`·`check_research check` 에 같은 값.
5. **작성자에게** — 「늦은 글. 웹 검색 없음」. US meta.json 에 `"late": true, "published": "<오늘 KST YYYY-MM-DD>"` 를 넣게 한다(조립이
   글 머리에 「늦게 올린 글」 한 줄을 단다). KR 은 조립기가 없어 작성자가 머리 카드 바로 앞에
   `<p class="caption late-note" data-late="<오늘>">늦게 올린 글 · <Y>년 <M>월 <D>일</p>` 한 줄을 쓴다 —
   `grep -c 'data-late=' kr_weekly_<KEY>.html` 이 1 이 아니면 작성자에게 돌려준다.
6. **STEP 4-R·5-R** — 그대로(`--date "$WD"` 가 같은 기록 파일을 잇는다).
7. **STEP 6** — 커밋 전에 갈아 놓은 파일을 되돌린다: `xargs git checkout HEAD -- < "$LW/pinned.txt"`(목록이 비었으면 건너뛴다).
   `data/period_scorecard.json` 은 커밋 목록에서 뺀다(현재 주 것이 main 에 있다 — 이력 행 `period_scorecard.jsonl` 만 올린다).
8. **STEP 7** — 알림 첫 줄 「늦은 글 <KEY>」.
