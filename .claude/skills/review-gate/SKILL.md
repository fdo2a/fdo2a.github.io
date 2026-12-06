---
name: review-gate
description: 발행 후 codex 미검토 발행본을 검토·정정하는 절차. 세션 시작 훅이 「codex 미검토 발행본 N건」을 알렸을 때, 또는 사용자가 검토 게이트·review_gate·미검토 발행본·발행본 검토를 언급할 때 사용한다. codex 는 읽기 전용으로만 돌리고, 지적 검증 → main 수정 → 게이트 재실행 → 원장 기록 → 커밋 순서를 따른다. 조판만 바뀐 건과 「판정 불가」 처리도 포함.
user-invocable: true
---

# 발행 후 codex 검토 게이트

세션 시작 훅이 「codex 미검토 발행본 N건」을 알리면 이 문서대로 한다.

**진행 여부를 묻지 않는다** (사용자 지시 2026-09-10). codex 가 지적하고 내가 근거
파일로 확인해 사실 오류로 판정한 것은 **정정·검사·`mark`·커밋·푸시까지 끝내고 결과만
보고한다.** 중간 승인 게이트는 없다. 다만 무관한 작업을 하러 연 세션이면 그 일을 먼저
하고, 검토는 그 뒤에 한다 — 훅은 알리기만 한다.

설계: `docs/superpowers/specs/2026-08-24-post-publish-review-gate-design.md`

## US·KR 무인 정정 (사용자 지시 2026-09-10)

**Claude 작성·최초 발행 → 로컬 러너의 Codex 읽기 전용 검토 → Claude 근거 검증·정정 → 검사·원장·커밋 → 러너 push** 순서다.
`python3 scripts/review_gate.py run --correct`가 기존 SHA 일치 초안과 새 초안을 모두 처리한다.
Claude 세션을 사람이 열 필요는 없다. launchd는 매시 실행하며 맥이 잠들면 깨어난 뒤 이어진다.
기본 `run`은 여전히 초안만 만든다. Codex와 Claude 호출 한도는 각각 US·KR 하루 2회다.

자동 정정의 Claude는 **원격 main의 임시 clone**에서만 작업한다. 사용자 작업 폴더는
pull하거나 수정하지 않는다. 아래 수동 절차의 main 수정·push 대신, Claude는 그 clone에서
검증·국소 정정·게이트·`mark`·커밋까지 하고 **Python 러너가 범위와 원장을 검증한 뒤 push**한다.
근거와 게이트 입력은 현재 날짜 데이터가 아니라 **대상 SHA의 발행 커밋 스냅샷**을 쓴다.
Codex 초안 존재만으로 완료 처리하지 않는다. 지적 없음도 Claude가 확인한 뒤 기록한다.

**문체 수정(2026-09-27)**: 같은 Codex 호출이 `prose_in.txt` 의 문장을 고친다(루틴 STEP 2.5 대체, US·KR 일간).
**2026-11-06 부터 codex 문체 몫은 지적만**(`review_gate.STYLE_REWRITE=False`) — 러너는 수정안을 만들지 않고, 문체 지적은 초안에서 떼어 `reviews/style_findings/`(git 제외)에 둔다. 정정 단계는 문체 지적을 받지 않는다. 그 전 2026-10-13-11-05 의 판은 **반영 중지(`style_pass.APPLY=False`)** — 러너는 수정안을 `reviews/style_proposals/` 에 기록만 하고 공개판 SHA 를 그대로 둔다. 초안 앞에는 「윤문은 공개되지 않았다」 안내가 붙으니, 인용이 공개판과 다르다는 이유로 지적을 기각하지 말고 공개판의 같은 자리 문장으로 확인한다. 아래는 반영을 다시 켰을 때의 절차다. 러너가 되꽂기·STEP 2.5 게이트를 통과시켜 `Style-Pass: codex` 트레일러로 먼저 푸시하고, 초안은 그 새 판의 이름을
받는다. 정정은 새 판을 원래 발행 커밋의 데이터로 본다. 원장은 문체 커밋이 건드리지 않는다.
설계 `docs/superpowers/specs/2026-09-27-post-publish-codex-style-pass.md`.
**주간·일본(2026-10-01)**도 같은 문체 수정을 받지만 Claude 자동 정정은 없다 — 그 초안(`<발행일>-weekly|kr_weekly|japan_posts-<sha7>.md`)은 아래 수동 절차로 처리한다. 설계 `docs/superpowers/specs/2026-10-01-period-codex-style-pass.md`.

실패·시간 초과·원격 변경은 정정 완료가 아니다. 초안을 보존하고 다음 tick에서 한도 내
재시도한다. 이미 준비된 초안은 대기 중 날짜가 지나도 정정 대상에 남는다. `reviews/runner.json` 오류와 `reviews/pending/*.claude.txt`에 결과를 남긴다.
전체 수정 범위는 아래 3단계와 같다. 검증된 사실 오류만 정정하고 기각·보류 이유도 남긴다.
재게시 여부는 push 결과와 GitHub Pages 배포 상태를 구분해 보고한다.

## 대원칙 — codex는 읽기만 한다

**검토 경로에서 codex에 쓰기 권한을 주지 않는다.** `--write`를 붙이지 않으면
codex-companion이 `sandbox: "read-only"`로 실행해 프로세스가 물리적으로 파일을 못 고친다.
수정하는 손은 언제나 하나여야 코드가 안 엉킨다.

막힌 문제를 codex에 **위임**할 때만 예외이고, 그때는 워크트리로 폴더와 브랜치를 가른다
(맨 아래 「위임」 절).

## 1. 최신 상태로 맞춘다

```
cd site && git pull --rebase
python3 scripts/review_gate.py pending
```

루틴이 매일 커밋하므로 로컬은 거의 항상 뒤처져 있다. rebase 먼저. 게이트는 뒤처진
상태에서도 발행본을 보지만(`origin/main`과 작업 폴더를 둘 다 본다), 고치려면 최신 판이
손에 있어야 한다.

출력에 「지금 본 판이 최신이 아닐 수 있다」가 붙어 있으면 fetch가 실패한 것이다. 그때의
「미검토 없음」은 믿을 수 없다.

### 기한이 지난 신규는 세지 않는다 (2026-11-06)

러너가 닿지 않는 오래된 「신규」는 미검토 개수·exit code·훅에서 빠지고 `pending` 꼬리에
「만료 N건」 목록(경로·sha)으로만 남는다(`scripts/review/expiry.py`). 나이는 **현재 내용이
공개된 날**로 잰다 — 조판만 바뀐 커밋은 건너뛴 발행 커밋 날짜(KST)와, 러너·`pending` 이 그 sha 를
처음 본 날(`reviews/seen.json`, 추적 안 함) 중 늦은 쪽(규칙 도입 때 이미 공개돼 있던 판은 커밋 날짜). US·KR·news 3일, 일본 일간 4일, 주간 7일 초과.
「수정됨」·「판정 불가」, 작업 폴더에만 있는 판, 공개일을 못 구한 판, sha 가 맞는 초안이 있는
판, 날짜 없는 파일은 만료되지 않는다. 원장은 쓰지 않는다 — 만료 항목도 이 절차대로 읽고
`mark` 할 수 있다. 사후 사실 검토를 포기한다는 뜻이므로, 기한 안에 러너가 실패한 글이 있으면
만료 전에 손으로 처리한다.

### 조판만 바뀐 것은 큐에 안 뜬다

`apply_readability.py`가 조판 사양을 고쳐 발행본 60여 편의 SHA를 한꺼번에 움직여도, 게이트는
**검토된 판을 조판 변환으로 밀어 새 판이 바이트 그대로 나오는지**를 보고 조용히 넘긴다.
통과하는 새 판은 하나뿐이라 그 사이에 다른 편집이 끼어들 수 없다. 아래에 「조판만 바뀐 N건」이
뜨면 원장을 정리한다.

```
python3 scripts/review_gate.py refresh              # dry-run — 무엇을 승인할지만 보여준다
python3 scripts/review_gate.py refresh --apply
```

`refresh`는 **「읽었다」고 기록하지 않는다.** `sha`·`at`·`findings`는 사람이 실제로 읽은 판을
가리킨 채로 두고 `accepted` 목록에 판을 하나 더한다. 신규 발행본과 「판정 불가」는 손대지 않는다.

**「판정 불가」는 「같다」가 아니다.** 셋 중 하나다 — ① 새 판의 조판 블록이
`scripts/review/known_blocks.py`에 등록되지 않았다 ② 마커가 없거나 둘 이상이다 ③ 기준이 될 옛
blob을 이 저장소에서 못 찾았다(force-push 뒤 gc, 얕은 클론). ①은 조판 도구가 새 CSS를 내기
시작했다는 뜻이므로 **그 블록을 눈으로 확인하고 등록**한다 — 자동으로 늘어나면 그 파일은
아무것도 막지 못한다. ③은 스스로 낫지 않으므로 그 글을 읽고 `mark`해서 끊는다.

**원장과 코드는 한 커밋으로 나간다.** 옛 코드는 `accepted`를 모르므로, 옛 판을 체크아웃하면
정리해 둔 51건이 다시 미검토로 뜬다. 손상은 아니고 소음이지만, 옛 판에서 `mark`를 돌리면 그
경로의 `accepted`가 지워진다.


## 2. codex에 읽기 전용 검토를 시킨다

### 먼저 초안이 있는지 본다

로컬 러너(`review_gate.py run`, launchd)가 us·kr 일간과 주간(weekly·kr/weekly)·일본(japan/posts·japan/daily) 발행본의 초안을 미리 만들어 둔다(`scripts/review/kinds.py`). Claude 자동 정정까지 하는 것은 us·kr 일간뿐이다.

```
ls reviews/pending/          # <날짜>-<섹션>-<sha7>.md
```

**파일명의 sha7이 현재 큐의 SHA와 같을 때만 그 초안을 쓴다** (`review_gate.py pending`
이 `경로 @ sha7 — 사유`로 판을 함께 낸다). 다르면 그 사이 글이
바뀐 것이므로 **버리고** 아래대로 직접 돌린다. 러너가 다루지 않는 섹션(thesis 등)은
언제나 직접 돌린다.

**초안은 검토 완료가 아니다.** codex가 읽었다는 것뿐이고, 3단계(지적 검증)를 건너뛰거나
초안이 있다는 이유로 `mark`하면 원장의 「읽었다」가 거짓이 된다. 원장은 **검증 담당 Claude가 근거와 함께 확인한**
판을 가리켜야 한다.

러너가 죽으면 초안이 안 늘어난다. 세션 시작 훅이 「미검토 N건 / 초안 준비됨 M건 / 러너
마지막 성공 …」을 한 줄로 내므로, 큐만 길어지는 것이 보이면 러너를 본다:
`launchctl list | grep fdo2a`, `~/Library/Logs/fdo2a-review-runner.log`.

### 초안이 없으면 직접 돌린다

한 번에 한 편. 아래 뼈대를 채워 `/usr/bin/timeout 1500 ~/.codex-pinned/bin/codex exec -s read-only -C <repo> -o <file> "<prompt>" < /dev/null` 로 보낸다(`/codex:rescue` 는 긴 답을 자른다). **읽기 전용임을 프롬프트에
명시**한다.

> 읽기 전용으로 검토만 해 줘. 파일을 고치지 말고 지적만 목록으로 돌려줘.
>
> 대상: `site/posts/2026-08-22.html` (한국어 미국 증시 모닝브리프 발행본)
> 근거 데이터: `site/data/market_data.json`, `site/data/econ_indicators.json`,
> `site/data/macro_metrics.json`, `site/data/stance.json`, `site/data/releases/*.txt`
>
> 세 가지만 본다.
> 1. **데이터 ↔ 본문 정합** — 본문의 수치·방향·날짜가 근거 데이터와 어긋나는 곳.
>    특히 지표의 증감을 좋다/나쁘다로 옮길 때 부호가 뒤집힌 곳(실업수당 청구 감소는
>    개선이다).
> 2. **논리 비약** — 근거가 지지하지 않는 단정, 앞뒤 절이 모순되는 곳.
> 3. **문장** — 한 문단에 주제가 둘 이상인 곳, 피동 종결 반복, 기계적 나열.
>
> 레이아웃·HTML·CSS는 보지 마. 별도 스크립트가 검사한다.
> 지적마다 «위치(§번호나 첫 문장) / 무엇이 틀렸나 / 무엇이 맞나(근거 파일과 값)»으로.

KR 브리프면 근거를 `site/kr/data/*`로, thesis 페이지면 `site/thesis/data/watch.json`과
`history.jsonl`로 바꾼다. **MLCC 산업 뉴스 로그(`site/thesis/data/mlcc_news.jsonl`)의
`title`·`body`는 사람이 쓴 문장**이므로 큐에 원고로 올라온다. 이건 레포 안의 데이터로
검증되지 않는다 — 각 항목의 `source_url`을 열어 본문의 수치와 대조하고, `confirmed:true`인데
1차 출처(공시·IR·회사 발표)가 아닌 항목을 특히 본다.

## 3. 지적을 검증한다

**근거는 그 글의 발행 커밋에서 꺼낸다.** 최신 `pull` 뒤의 작업 폴더 데이터를 열면 안 된다 —
`data/*.json`·`kr/data/*.json` 은 날짜별이 아니라 한 자리를 덮어쓰므로, 어제 본문을 오늘
데이터와 맞대면 **정상인 글이 사실 오류로 판정된다.** 러너는 이미 발행 커밋에서 읽으므로
사람 검증도 같은 판을 봐야 한다. 자동 정정에서는 이게 유일한 게이트라 여기서 틀리면
잘못된 정정이 그대로 나간다.

```
python3 - <<'EOF'
import sys, os; sys.path.insert(0, 'scripts')
import review_gate as g
root = os.getcwd()
path, sha = 'posts/2026-09-08.html', '<pending 이 찍은 40자리 sha>'
c = g.publish_commit(root, path, sha)
g.snapshot(root, c, (path, 'data'), '/tmp/snap')   # kr 이면 'kr/data'
print(c)
EOF
```

**본문 기준일과 근거 기준일이 다르면 그것은 정정 근거가 아니다.**

`publish_commit` 은 조판만 바꾼 커밋(방문 통계 소급 등)을 건너뛰어 본문이 들어온 커밋을
돌려준다. 그래도 근거 `report_date` 가 글 날짜와 다르면(소급 발행, 문장을 고친 재발행)
러너는 그 글을 자동 검토에서 빼고 훅에 `[사람검토] 근거` 로 띄운다 — 그 날짜의 데이터가
담긴 커밋을 직접 찾아 위 스냅샷의 커밋 자리에 넣고 수동으로 검토한다.

**codex 지적을 그대로 받아쓰지 않는다.** 근거 파일을 직접 열어 확인한 뒤 채택·기각을
가른다. **이 확인이 유일한 게이트다** — 승인을 받는 자리가 아니라, 둘(codex 의 지적과
근거 파일)이 같은 말을 하는지 내가 보는 자리다. 여기서 갈린 결과는 이렇게 처리한다.

| 판정 | 처리 |
|---|---|
| 사실 오류 (근거 파일이 본문과 어긋난다) | **바로 정정하고 끝까지 밀어 커밋·푸시** |
| 오인용 (codex 가 본문을 잘못 읽었다) | 고치지 않는다. 이유와 함께 **사후 보고** |
| 해석·문장 문제 (판단이 갈린다) | 고치지 않는다. **사후 보고** — 고칠지는 사용자가 정한다 |

사실 오류만 정정 대상이라는 규칙은 그대로다. 바뀐 것은 **정정 전에 묻지 않는다**는 것뿐이고,
기각분과 보류분은 마지막 보고에 반드시 함께 낸다.

## 4. main에서 고친다

채택한 지적만 `site/`에서 직접 수정한다. 발행본은 이미 공개된 글이므로 **정정 범위를
최소로** 한다. 문장을 다시 쓰고 싶은 충동은 기각한다.

## 5. 검사하고 기록한다

```
python3 scripts/verify_post.py posts/2026-08-22.html
python3 scripts/check_session.py --html posts/2026-08-22.html --datadir data --market us
python3 scripts/review_gate.py mark posts/2026-08-22.html --findings 3
```

KR 발행본이면 `--datadir kr/data --market kr`로 바꾼다.

일본 일간(`japan/daily/<S>.html`)은 `check_session.py` 대신, 근거를 발행 커밋에서 꺼내(3절 스냅샷의 경로를 `g._period_evidence(root, c, item)` 로 — 그 커밋에 없는 경로를 넘기면 `git archive` 가 통째로 실패한다. 연구 원장 `research/jp` 와 발행 기록 `japan/data/daily/runs/<S>.json` 이 여기 든다) `python3 scripts/check_japan_daily.py --html japan/daily/<S>.html --session <S> --root /tmp/snap` 을 돌린다. 2026-12-07 세션부터는 이것이 연구 원장 대조(발행 기록의 해시까지만 읽는다 — 「연구 원장 …」 줄)를 겸한다. 「일본은행 절을 판정할 수 없다 — … covered.json 이 없다」 한 줄은 11/27 부터 있던 한계(장부는 실행 때만 만들어진다)라 정정 사유가 아니다 — 그 줄을 빼고 나머지 위반을 읽는다.

**시황 게이트를 여기서 다시 도는 이유**: 루틴이 발행할 때 이미 한 번 돌지만, 그때는
그날 데이터로 돌았다. 여기서는 **커밋된 데이터와 공개된 글**을 맞대 본다 — 발행 후에
데이터가 다시 커밋됐거나(수집 재실행), 4단계에서 손으로 고치며 「오늘의 장」 문단의
수치·표식을 건드렸을 때 그것이 드러나는 자리다. 「오늘의 장」이 실린 첫 발행본은
이 검사를 반드시 통과시킨 뒤 `mark`한다.

`verify_post.py`가 「수치가 움직였다」고 잡는 것은 **정상이다.** 틀린 숫자를 고쳤으니
움직이는 게 맞다. 출력에 나온 사라진 값·생긴 값이 의도한 정정과 일치하는지 눈으로
대조하고 넘어간다. 의도하지 않은 값이 섞여 있으면 거기서 멈춘다.

`mark`가 원장에 남기는 SHA는 **정정 후** 내용이다. codex가 읽은 것은 정정 전 판이므로
**정정하면서 새로 넣은 오류는 아무도 다시 안 본다.** 그래서 4단계의 「최소 범위」가
규칙이고, 반영한 지적은 하나씩 눈으로 확인한 뒤 넘어간다.

## 6. 커밋·푸시한다

```
git add posts/<날짜>.html kr/posts/<날짜>.html reviews/index.json
git diff --cached --stat        # 이 목록이 정정 범위와 같은지 눈으로 본다
git commit && git push
```

**`git add -A` 를 쓰지 않는다.** 승인 게이트가 없어졌으므로, 앞선 무관한 작업의 변경이나
이미 staged 된 파일이 검토 없이 공개 레포로 나갈 수 있다. 정정한 발행본과 원장만 담는다.

**여기까지가 한 묶음이다.** 정정해 놓고 푸시를 미루면 공개된 글은 틀린 채로 남는다.

메시지 본문에 **무엇을 왜 고쳤는지** 남긴다. 지적 상세를 따로 파일로 남기지 않으므로
커밋 메시지가 유일한 기록이다.

지적이 0건이어도 `mark`는 한다. 「읽었고 문제가 없었다」와 「아직 안 읽었다」는 다르다.

---

## 보고 계약 — 근거 없으면 고친 게 아니다 (2026-09-19)

**범위는 「보고 계약 강화」다.** Python 이 아래 세 항목을 검사하게 되는 게 아니다 —
검증 주체는 사람(또는 정정 세션)이고, 이 절은 무엇을 적어야 보고가 완결되는지를 정한다.
설계 근거: `docs/superpowers/specs/2026-09-19-agent-workflow-video-adoption.md`.

「고쳤다」는 보고는 셋을 달고 온다. 하나라도 없으면 완료로 치지 않는다.

| | 무엇을 | 왜 |
|---|---|---|
| ① | 바꾼 **파일:줄** | 「고쳤다」가 어디를 가리키는지 없으면 검증이 불가능하다 |
| ② | 그 변경을 통과시킨 **게이트 명령과 출력 한 줄**, 그리고 **대상 SHA** | 게이트를 돌렸다는 말과 돌린 결과는 다르다 |
| ③ | 뚫렸던 경로를 **재현해 이제 막히는 것을 본 흔적** | 게이트는 한 겹 더 파야 막힌다 — 고친 자리의 이웃 경로가 그대로면 같은 고장이 옆문으로 다시 들어온다 |

**예외 — 이 경우는 세 항목 누락이 아니다.**

- **지적 0건·전부 기각**: 바꾼 본문이 없으므로 ①③ 대신 **「수정 없음과 그 이유」**를 적는다.
  「지적이 0건이어도 `mark`는 한다」는 위 규칙과 충돌하지 않는다.
- **의도한 비정상 종료**: `verify_post.py` 가 「수치가 움직였다」로 exit 1 을 내는 것은
  정상이다(5단계). ② 에는 그 출력과 **왜 그 움직임이 의도된 것인지**를 같이 적는다.
- **문서만 바뀐 변경**: ② 는 해당 문서의 게이트
  (`python3 -m pytest scripts/common/tests/test_agent_docs.py`)로 갈음한다.

## 같은 지적이 세 번째면 멈춘다 (2026-09-19)

검수는 승인이 날 때까지 반복하되, **같은 지적이 3회째 돌아오면 고치기를 멈추고** 지적과
내 반박을 나란히 적어 사용자에게 올린다. 세 번 같은 말이 돌아온다는 건 대개 고칠 대상이
본문이 아니라 **게이트나 계약**이라는 뜻이다. 로컬 세션에서는 그 전에 재검토 3회째부터 Fable 서브에이전트가 남은 고리를 맡는다(`../COLLABORATION.md` 「codex 검토가 3회째로 가면 Fable 이 맡는다」) — 거기서도 같은 지적이 두 번 되풀이되면 여기서 멈춘다(이미 Fable 세션이면 넘기지 않는다).

무인 경로에는 이게 러너에 박혀 있다 — `review/runner.py` 의 `ROUND_CAP`. **같은
발행본**의 자동 정정이 3회 실패하면 더 부르지 않고 훅에 `[사람검토]` 로 띄운다.
날짜가 바뀌어도 풀리지 않는다(하루 상한과 달리 누적이라야 의미가 있다). 그 사이
`remote main changed` 같은 재시도성 실패는 회차로 세지 않는다.

**아래 「위임」 규칙과 헷갈리지 않는다.** 그쪽은 *내가 구현을 못 해내고 있을 때* codex 에
쓰기를 맡기는 것이고, 이쪽은 *같은 발행본의 정정이 계속 실패할 때* 사람에게 넘기는 것이다.
트리거도 다르고 받는 쪽도 다르다.

**한계 — 지적 「단위」가 아니라 발행본 단위다.** 어떤 지적이 반복되는지까지는 세지 않는다.
지적 식별자를 영속화하는 일은 미뤄 뒀다(`../plan-archive-2026-09.md` 2026-09-19 「남은 빚」).

## 위임 — 막힌 문제를 codex에 넘길 때

같은 문제가 두 번 실패하면 먼저 `../COLLABORATION.md` 「모델 고르기와 막힘 승격」대로 Fable 서브에이전트에 한 번 넘기고, 그래도 막히면 codex 에 넘긴다. 이때만 codex가 쓰기를 한다.

```
git worktree add .claude/worktrees/fix-<topic> -b fix/<topic>
```

`/codex:rescue`에 작업 폴더를 `site/.claude/worktrees/fix-<topic>`으로 지정하고 수정을
맡긴다. 브랜치가 갈려 있으므로 그동안 나는 main에서 다른 일을 해도 안전하고, 루틴이
main에 푸시해도 부딪히지 않는다.

끝나면 diff를 읽고 판단한 뒤 main으로 가져온다.

```
git -C .claude/worktrees/fix-<topic> log --oneline main..
git diff main..fix/<topic>
git merge fix/<topic>        # 또는 필요한 부분만 cherry-pick
git worktree remove .claude/worktrees/fix-<topic>
git branch -d fix/<topic>
```

`.claude/worktrees/`는 gitignore 대상이라 루틴의 `git add -A`에 딸려가지 않는다.

## 매일 검증 알림 (2026-11-08)

이 절차의 결과(원장·초안·만료)는 매일 아침 텔레그램으로 사용자에게 간다 — `scripts/verify_digest.py`(launchd `com.fdo2a.verify-digest`). 원장 형식·분류 규칙·`check_numbers.py --json` 출력을 바꾸면 알림이 거짓을 말할 수 있다. When changing those: read `docs/superpowers/specs/2026-11-08-daily-verify-digest.md` before touching `scripts/review/digest.py`.

발행 건별 알림(`scripts/verify_publish.py`, launchd `com.fdo2a.verify-publish` 5분)은 US·KR 일간의 발행 전 기록(`verification/<m>/<D>.json`)을 읽는다 — 기록 형식이나 `verification/record.py` 의 다이제스트를 바꾸면 맥의 짝 확인이 거짓 불일치를 낸다. When changing those: read `docs/superpowers/specs/2026-11-08-telegram-prepub-records.md` before touching `scripts/review/publish_watch.py` or `scripts/verification/repo_check.py`.

## 알아 둘 함정 (2026-12-06 로컬 기록에서 옮김)

- **발행본을 여러 편 고칠 때(소급)**: 고치기 전에 `review_gate.py pending --hook` 으로 미검토 수를 재고, 고친 뒤 다시 잰다. 숫자가 제자리로 돌아오지 않으면 범위를 줄이거나 변환을 `review/known_blocks.py`·`prose.transformed()` 에 등록한다 — 아니면 아카이브 전체가 미검토 큐로 쏟아진다.
- **기간 리포트 검토에 recap 만 주면 오탐이 난다.** `recap_source` 는 발행본을 섹션 제목·짧게 자른 리드·수치 목록으로 줄인 것이라 원문 문장 대부분이 없다. 근거 목록에 일간 원문(`posts/*.html`·`kr/posts/*.html`)을 함께 넣고, 검증할 때도 원문을 연다. 반대로 주간본이 일간 원문에 없는 조건을 새로 만든 것은 진짜 지적이다.
- **「러너 마지막 성공 N시간 전」이 러너 정지가 아닐 수 있다.** 먼저 `~/Library/Logs/fdo2a-review-runner.log` 의 「정정·푸시 완료」 줄과 `reviews/runner.json` 의 `errors` 를 본다. 러너 자동 대상은 `scripts/review/kinds.py` 의 섹션뿐이다 — news·kr/news·thesis 는 자동 검토가 없어 손으로 안 읽으면 만료로 쌓인다.
- **근거는 발행 커밋에서 꺼내는 것이 정본이다.** 발행 커밋이 없어 `data/history/*.jsonl` 로 역산할 때 믿을 수 있는 것은 `indices` 와 날짜별 스냅샷(`portfolio`·`stance`·`macro`)뿐이다. `commodities`·`fx`(2026-10-12 이전 발행분), `yields` 의 2Y(`basis.yields` 가 `cut_1600_et` 가 아닌 행 — 네이버 종가인지 FRED 로 메운 값인지 행에 남지 않는다), 요인분해·장중·VIX 는 역산하면 오탐이 난다. 매크로 축 요약 바와 아래 표의 추세 열이 다른 것은 발행본 오류가 아니다.
