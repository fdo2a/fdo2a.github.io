# 일본 일간 「시장 판단 및 전략」과 연구 원장 `research/jp` (2026-12-04)

계획·검토 기록: `../plans/2026-12-04-일간-시장판단-전략-합치기.md`(레포 밖) 「일본 일간」·「확정」.

## 무엇을 바꿨나

- `comment` 절 제목 「전략 코멘트」 → 「시장 판단 및 전략」. 적용은 `common/judgment.py` — 글에 새 제목 `<h2>` 가 있으면 날짜와 상관없이 새 계약, 거래일(글 파일 이름 날짜) `REQUIRED_FROM`(2026-12-07)부터는 새 계약 의무. 수집 파일의 `report_date` 로 고르지 않는다(한 자리를 덮어써서 옛 글 재검사에서 틀린다 — 설계 5회차 #3). 그 전 세션은 바이트 그대로 렌더·검사된다(`daily_render.titles`, `judgment_layout`).
- 연구 원장을 일본에 새로 만든다(사용자 12/04 「없으면 만들고 있으면 수정해」). 시장 `jp`, 시간대 Asia/Tokyo(`research_ledger.ZONES`). `late-cycle` 은 없다 — 일본 일간에는 보충 발행이 없다.
- 절 안 사고 순서는 US·KR 과 같다(머리 문단 → `<h3>` 주제 블록 1-2 → 전략적 시사점 → 「판단 점검」). 일본 시사점에는 「시장 기대와의 차이」를 쓰지 않는다 — 기대 원천이 없고 `_CONSENSUS` 가 막는다(그대로 둠).

## 원장은 실행의 산출물이다 (설계 2회차 #5)

처음 안은 원장을 고정 입력(`inputs.json` 의 `files`)에 넣었다. 그러면 `--pin` 이 시작 HEAD 를 복사한 뒤 리서치 인계가 원장을 늘려 `_moved` 와 충돌하고, 발행기는 자기 산출물만 manifest 에 넣으므로 원장을 커밋할 수 없었다(1회차 #5). 그래서:

1. `--pin` 이 고정 커밋의 `research/jp/`(없으면 빈 원장)를 `$D/root/research/jp/` 에 꺼낸다. `inputs.json` 에는 `research` 로 따로 적고 `files` 에는 넣지 않는다.
2. 리서치 인계(오케스트레이터 STEP 1.5)가 그 사본에만 `research_ledger.py append --root $D/root/research/jp`.
3. 래퍼가 게이트 전 — 고정 커밋 원장 바이트가 사본의 앞머리, 고정 evidence 가 그대로, evidence 이름 = 내용 해시, `read_records` 검증 통과 — 를 보고, 게이트 뒤 사본이 그대로인지 견준다. 통과할 때만 `gates.json` 에 `research_sha256`·`research_evidence`(새 evidence 해시 목록). 원장이 아예 없으면 `null`·`[]`.
4. 발행기(`verified_research`)가 그 해시의 사본 바이트를 `research/jp/ledger.jsonl`·`research/jp/evidence/<sha>` 에 쓰고 manifest·`written` 에 넣는다. 레포의 원장이 사본의 앞머리가 아니면(그 사이 누가 덧붙였으면) exit 4. `verify-head` 도 HEAD 의 원장·evidence 를 기록과 견준다.
5. 시작 가드(`jpd_clean_start.is_output`)는 원장과 `evidence/` 접두를 발행 산출물로 보고, 지금처럼 `written` 해시로 설명되는 것만 되돌린다. 손으로 고친 원장은 exit 3.
6. 실패한 실행의 원장 사본은 `$D` 와 함께 버려지고 다음 실행이 HEAD 에서 다시 꺼낸다.

## cycle 표식은 조립이 붙인다

작성자 본문 계약(절 여는 태그는 글자 그대로의 꼴만)은 그대로다. `build_japan_daily assemble` 이 사본에서 세션 S 의 마지막 `jp` cycle 을 읽어(`session_cycle`) `_v2_number_sections` 가 `comment` 여는 태그에 `data-research-cycle` 을 단다. S 의 cycle 이 없으면 조립 실패(「연구 원장: …」). `section_tag_re` 는 comment 에 한해 그 속성을 받는다. 그래서 cycle 을 고쳐 다시 덧붙이면 다음 조립이 새 cycle 을 단다.

## 접힌 판단 기록을 두지 않는 이유 (설계 1-4회차)

US·KR 은 원장 내용을 접힌 기록으로 싣는다. 일본에서는 원장 글자·숫자를 지면에 옮기는 길마다 게이트와 부딪쳤다.

- 1·2회차: 재평가 문단의 과거 기준값이 `_invented`·`_check_b_numbers` 에 막힌다.
- 3회차: 과거 값이 오늘 값과 같으면(11/27 글의 콜금리 1.227% = 12/03 스냅샷 값) `_check_unbound`·`_check_refs` 가 막고, 당일 계산값(`-9.0bp`)은 원장을 거쳐 통과해 버린다.
- 4회차: 원장 글자를 그대로 실은 기록이 `check_style` 작업 어휘(`market_data.json`·「판정 불가」)에 걸린다.

같은 갈래가 네 번 나와 모양을 바꿨다. 원장의 글자·숫자는 지면에 나오지 않는다. cycle 의 모든 가설(candidate·reviewed·unresolved)은 작성자가 `comment` 절 안에 `<p data-hypothesis="id">` 로 쓰고, 그 문단은 지금 일본 게이트 전부를 예외 없이 받는다. 숫자는 오늘 값(`data-ref`)만, 기준은 낱말과 날짜로 쓴다. 수치 문턱은 원장에만 있고 다음 날 채점도 원장으로 한다. 회귀 시험이 `1.227%`·B 날 `12.2bp` 문단이 지금처럼 막히는지 본다(`scripts/japan/tests/test_daily_judgment.py`).

게이트(`daily_gate._check_judgment`): comment 절 하나, 그 `<h2>` = `judgment.TITLE`, comment 밖 `data-hypothesis` 없음, cycle 표식 있음, 원장을 읽었음, 그리고 `research_gate.check_daily`(가설 누락·cycle 밖 id·뒤 기록이 붙은 cycle).

## 발행 뒤 재검사는 앞머리까지만 (설계 4회차 #5)

`review_gate.publish_commit` 은 정정 커밋을 집을 수 있고, 그 커밋의 원장에는 뒤 세션 기록이 붙어 있어 `stale` 로 떨어진다. 그래서 근거 폴더에 발행 기록 `japan/data/daily/runs/<S>.json` 이 있으면 `check_japan_daily.load_research` 가 그 `research_sha256` 과 해시가 같은 앞머리까지만 읽는다(`read_records_prefix`, 맞는 앞머리가 없으면 위반). 발행 전 실행(`$D/root` 에 발행 기록 없음)은 원장 전체를 읽는다. 근거 꺼내기: `review/kinds.optional_evidence` 에 `research/jp`·`runs/<S>.json`, `review_gate._wanted` 는 `research/` 아래를 확장자 없이 꺼낸다(evidence 는 확장자가 없다).

일본 일간 발행 뒤 정정은 수동 경로다(5회차 #5) — `REVIEW_GATE.md` 수동 정정 지시에 `check_japan_daily --root <근거 폴더>` 한 줄을 넣었다. 재검사가 `boj/covered.json` 이 없어 원래부터 실패하는 것은 11/27 부터 있던 한계로 범위 밖이다.

## 범위 밖 — 일어난 적 없음

- 원장 rebase 충돌(두 실행이 같은 세션에 동시에 덧붙임) — 세션 잠금이 한 실행만 허용한다. 일어나면 발행기의 exit 4 로 드러난다.
- 손으로 고친 사본 원장 — 래퍼가 앞머리·검증으로 멈춘다(막는 장치를 더하지 않음).
- 일본 주간이 원장 요약을 싣는 일.
