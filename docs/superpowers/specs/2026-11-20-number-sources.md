# 모든 숫자 발행 전 확인 — 숫자 출처 검사 (US 루틴 1차, 2026-11-20)

대상: US 일간 `posts/D.html` + US 뉴스·산업 글 `news/D.html`. 코드: `scripts/common/numsrc.py`(문법·칸·이력), `scripts/us/facts.py`(칸 풀이기), `scripts/us/number_sources.py`(US 자리 규칙), `scripts/common/article_numbers.py`(기사·텔레그램 숫자 목록), CLI `scripts/check_number_sources.py`. 설계 검토는 codex 3회(상한) — 3회차 지적 두 갈래(「.5%」, 문단 안 재배치)는 사용자 「추천대로 해」로 받아 아래 §2.1·§7.3 에 반영했다. 계획·결정 기록: `../plans/2026-11-20-모든-숫자-발행-전-확인.md`.

## 0. 점검표(codex 설계 검토 1-3회와 같은 13개)

**막을 것**: ① 보이는 숫자가 어느 칸에도 안 들어감 ② `data-ref` 숫자가 칸 값과 다른데(값·부호·단위·배율) 「자료로 확인」 ③ 없는·못 읽은·`invalid` 칸을 가리키는데 통과 ④ 기사 표식 숫자가 **그 기사** 목록에 없는데 「기사와 일치」 ⑤ 숫자 목록이 지금 요약과 짝이 아닌데 대조에 씀 ⑥ 표식 하나가 수량 둘 이상·수량이 표식 경계를 넘음·표식 겹침 ⑦ 「제외」 선언으로 값 숫자를 뺌 ⑧ 기존 표 차단 약화 ⑨ 기사 원문이 공개 레포에 들어감 ⑩ 기록·알림의 칸 합 ≠ 숫자 수, 뉴스 글 기록이 알림까지 안 닿음, 옛 기록을 못 읽음 ⑪ 숫자·문단을 지우거나 표식만 바꿔 맞췄는데 기록에 안 남음 ⑫ 값으로 칸을 찾아 줌·자유 조합 계산 ⑬ 표식을 달 수 없는 자리의 숫자가 세는 범위에서 빠지거나 대조 없이 「자료로 확인」.

**범위 밖**: 맞는 값을 다른 주어에 붙인 문장, 방향어와 부호의 해석(11/19 원칙 — 사후 정규식 검증 금지), 기사 자체의 오류(「기사와 일치」≠「맞다」), 숫자 없는 수량어·그림 속 숫자·속성값, 쟁점 분석·편집자 노트 안 숫자의 진위(세기는 한다), KR·일본·주간과 차단 전환(2·3차, 2주 뒤 사용자 결정).

## 1. 지금 상태 — ① 재측정(11/12·13·16·17·18 다섯 편, 발행 커밋 자료)

- 새 문법의 숫자열: 편당 1,434-1,556(보이는 글 전체). 수량: 1,284-1,415. 기존 `check_numbers` 토큰은 741-800.
- 문장 수치(표·위임 밖, 기존 토크나이저 927개)의 출처: 자료 잎 그대로 874(market_data 498 · intraday 102 · macro.json 69 · fund_board 60 · macro_metrics 38 · auctions 36 · movers 33 · econ_indicators 30 · calendar 8), 계산처럼 보이는 것 37(그중 진짜 계산은 WTI−브렌트 차 6·성장−가치 등락률 차 1·이력 누적·bp 변화 5 정도, 나머지는 우연 일치), 어디에도 없음 16(보도된 FedWatch 확률, 기간 상대수익 차 = 깊이 2, 전일 2s10s).
- **결론**: 연산은 설계 그대로(`diff·sum·ratio·pctchg·rank·gap` + 이력 `ret·chgbp·streak`). 이력 파일(`data/history/market.jsonl`) 행에 상태 칸이 **없다**(확인함) → 이력 연산은 늘 U. 상태 칸 없는 파일(intraday·movers·econ_indicators)의 165개(18%)와 별칭이 없는 macro.json 69개(7%)는 처음 2주 U 다.
- 표식 없는 옛 글을 새 검사로 돌리면: 표 대조(T) 660-694 · 세지 않은 숫자 263-295 · 확인 불가 360-459(표식 없음 213-305, 코드 블록 124-156). 칸(R)·기사(A)는 표식·숫자 목록이 생긴 뒤부터.

## 2. 틀

### 2.1 숫자열과 수량
- **보는 글**: `us.number_audit._Stream`(같은 파서)의 흐름 — 엔티티를 풀고, 전각→반각, 인라인 태그는 붙여 읽고 블록 경계에서 끊는다. 숨김·SVG 는 보이지 않으므로 세지 않는다(그 숫자는 `check_numbers` 가 막는다). `<title>`·메타 설명·대체 문구는 따로.
- **숫자열** = `\d(?:[\d,]*\d)?(?:\.\d+)?` 의 최대 일치 + **앞 0 생략 소수 `.5`**(공백·괄호·부호·$·문두 뒤에서만 — `us/number_audit.py:40-43` 규칙 그대로, 「했다.5%」의 5% 는 5%). 「.5%」= 0.5%(3회차 #2).
- **수량** = `[부호][$] 숫자열 [배율] ( [빈칸] 숫자열 배율 )* [단위]`. 배율 조·억·만·천(합성 「천만」「백만」 포함, 뒤로 갈수록 작아야 이어짐), 영문 K·M·B. 「80만 3000원」처럼 배율 없는 꼬리는 앞 배율보다 작고 세 자리 이상일 때만 같은 수량. 단위는 닫힌 목록(`numsrc.UNITS`). 범위 「3~6개월」은 수량 둘이 단위를 같이 쓴다. 천 단위 구분이 아닌 쉼표(「3,4위」)는 값을 정하지 않는다.
- **X-코드**(값이 아닌 숫자): 날짜·시각·분기·회계연도·연도(코드 문법), 고정 이름(`config/number_sources.json` 의 `fixed_terms` — 만기·지수·문서 이름, 닫힌 목록), 영문자에 붙은 식별자(「CLF27」「912810UZ9」; 값 꼬리 K·M·B·x·bp·p 는 제외).
- **부호**: `_TOK` 와 같은 경계 — 부호 글자 앞이 ASCII 글자·숫자·밑줄이거나 「숫자.」「숫자,」이면 부호가 아니다(「3-6개월」은 범위). 한글 뒤는 부호다(「나스닥-0.42%」).
- **귀속**: 숫자열은 정확히 한 수량에 속한다. 불변식 두 층 — `Σ칸(수량) == 수량 수`, `Σ칸(숫자열) == 숫자열 수`, 그리고 **수량 문법과 따로 다시 센 보이는 글의 숫자열 수 == 수량에 든 숫자열 수**. 어긋나면 exit 2. 시험: 기존 `_TOK` 토큰 구간은 모두 한 수량 안(11/05 고정 글).

### 2.2 칸(배타, 수량마다 하나)
T 표 대조 · R 자료 칸(`data-ref`) · A 기사 목록 · G 텔레그램 원글 목록 · W 검색 발췌 · X 세지 않은 숫자 · U 확인 불가(나머지 전부). 판정 순서: 구역(X) → T → 표식 → X-코드 → 상속(텔레그램·요약 문단·블록 제목) → 코드 블록·그 밖 U.

**표식 문법**: `span[data-ref|data-src|data-nx]`. 한 표식 안 수량은 정확히 하나이고 부호·배율·단위까지 안에. 수량이 표식 경계에 걸치거나(`<span>7,323</span>.63`, `.<span>5%</span>`), 표식이 겹치거나, 한 표식에 수량이 둘이면 U 「표식 오류」. 수량이 없는 표식은 `marker_empty` 로 센다.

### 2.3 T 는 맞춰 본 노드만
`number_audit.audit(…, trace=)` 가 판정과 무관한 부산물로 흐름 항목마다 갈래를 돌려준다(판정·종료 코드·출력 불변 — 회귀 시험과 골든 CLI 출력). T = 시장 표 6종에서 **값을 맞춰 보고 위반이 없었던 칸**(`Result.cells_ok` — `owned` 는 틀린 칸도 담는다) + 위임 노드(섹터 기간 표 `spf-val`, 트렌드 유닛 `data-fund-board`, 유동성 표·표식 문단, 매크로 표식 행의 추세·숫자 하나 칸). 수량의 글자가 전부 T 항목 안일 때만 T. 그 밖의 코드 블록(입찰 표·일정·지표 해부·연구 원장 요약·매크로 미표식 행)은 U 「코드 블록(표식 없음)」. 제목·메타는 같은 인쇄 꼴의 본문 수량이 U·X 가 아니면 그 칸, 아니면 U. 쟁점 분석(`data-contested`)·편집자 노트(`data-editor-note`)는 구역째 X(건수 따로).

## 3. 자료 숫자 — `data-ref="별칭:경로[|abs][|lvl]"`
- 별칭(닫힌 표): `md` market_data · `id` intraday · `ei` econ_indicators · `mm` macro_metrics · `mv` movers · `fb` fund_board · `au` auctions · `lq` liquidity · `cal` calendar · `rl` 연구 원장(`rl:<기록 id>.<경로>`, 이번 cycle 과 그 candidate·reviewed 기록만) · `dv` 계산값. 키는 공백·& 를 빼고 대소문자 없이(둘 이상 맞으면 칸 없음), 목록은 `[id|key|name|label_ko|fred_id|term]`.
- **스키마 표**(`facts.SCHEMA`)가 경로 꼴마다 인쇄 단위·부호 유무·묶음/자산/필드·배율·관측일 자리를 준다. 표에 없는 경로·숫자가 아닌 잎 = U 「칸 없음」. `cal`·`lq` 는 지금 칸이 없다(일정은 날짜뿐, 유동성은 T).
- **값으로 칸을 찾아 주지 않는다**(끝자리 +1 의 65% 가 다른 칸과 맞는다). 불일치는 가리킨 칸만 본다.
- **계산값**: `dv:diff|sum|ratio|pctchg(a,b)` — 같은 묶음 두 자산의 같은 필드, 또는 한 자산의 두 날짜(last↔prev, level↔week_ago). `dv:rank(md:묶음,필드,키)`(큰 값 1위), `dv:gap(값칸,rl:문턱칸)`. 피연산자는 기본 칸만(깊이 1). 이력 연산 `ret·chgbp·streak` 은 상태 칸이 없어 U 「칸 무효」. 금리 수준 차는 %p·bp, 등락률 차는 %p, 비율은 배·%.
- **표시 규칙**: 값은 인쇄 자리로 반올림해 같아야 한다(반 자리 허용, 이중 반올림 없음). 부호를 인쇄했으면 같아야 하고, 부호 있는 **음수** 칸을 부호 없이 쓰면 `|abs` 가 있어야 한다(양수는 그대로 — 구현 해석). 단위는 칸의 허용 집합, 배율은 숫자 크기로(「160억 달러」= 1.6e10). `|lvl`: 유효숫자 2개 이하이고 차가 마지막 유효 자리 1단위 이내(「7,300선」↔7,323.63; 「7,000선」도 규칙상 통과).

### 3.1 상태(값 대조 전에)
| 별칭 | 받는 조건 |
|---|---|
| `md` | `complete is true`, `missing` 에 같은 묶음 항목 없음(꼴 「묶음/이름[/문제]」 — 보수적으로 묶음째), fx·원자재 행 `basis == close_1600_et`, `report_date ==` 글 날짜 |
| `mm` | `book_state == "ok"`, `report_date ==` 글 날짜 |
| `fb` | 파일 `status == "ok"`, `missing` 에 없음, 유닛 `status == "ok"` |
| `au` | `ok`·`complete` 둘 다 `true` |
| `cal` | `complete is true`, 행 `status == "confirmed"` |
| `lq` | `status == "complete"` |
| `rl` | 원장 읽기 성공, 이번 cycle 이 참조한 기록 |
| `ei`·`mv` | 상태 칸이 없다 — 늘 U |
| `id` | 2026-11-28 부터 칸 — intraday.json `collect` 도장(11/23 수집부터)이 status ok·required_ok·자산이 missing 밖일 때만, 관측일 `collect.as_of`. 그 전 파일(도장 없음)은 칸 무효 |
| `dv` | 피연산자 상태의 나쁜 쪽, 이력 연산은 U |
어기면 invalid → U 「칸 무효」. 관측일이 글 날짜와 다르면 stale — R 로 세되 `stale_refs` 에 건수. 시험: 값·날짜가 맞는 칸에서 complete=false / missing 항목 / book_state≠ok / 상태 키 삭제 / 문자열 "true" / `ei:` / basis≠16:00 — 모두 U.

## 4. 뉴스 숫자
- 수집 잡(`fetch_news.py`·`fetch_telegram.py`)이 요약 뒤에 본문·제목의 수량을 정규화해 **`data/news/numbers/D.json`·`data/telegram/numbers/D.json`** 에 쓴다(설계의 `data/news/D.numbers.json` 과 다름 — `check_news.load_collected` 가 `news/*.json` 의 마지막 파일을 「최근 수집분」으로 고르는 길이 있어 하위 폴더로 뺐다). 워크플로의 `git add data/news`·`data/telegram` 이 그대로 담는다.
- 꼴: `{report_date, extractor:"v1", items:[{guid, summary_sha, title_numbers, body_numbers, n, summary_check:{status, missing}}]}`, 숫자 = `[값, 갈래, 통화]`(갈래 pct·pp·bp·times·money·num, 통화 닫힌 목록). **허용 목록 직렬화**(`article_numbers.serialize`) — 본문 낱말을 심어도 파일에 없다(시험). 글자 자리는 guid 와 `missing`(우리 요약의 표기, 12개·20자)뿐. 매체 약관은 코드로 확인할 수 없다.
- 일치: 갈래가 같고, 통화가 둘 다 있으면 같고, 목록 값을 **글에 인쇄된 자리**로 반올림한 값이 글의 값(절대값). 같은 guid 둘 이상 / 그 기사 항목 없음 / `summary_sha` ≠ 지금 요약 해시 → 그 기사 목록 사용 불가(U 「목록 없음」). 본문을 못 받은 기사는 제목 숫자만, 같은 요약이면 앞 판 항목을 옮긴다(`write_day`).
- 요약 ⊂ 본문: 같은 자리에서 보고 `missing` 과 수집 로그에만 남긴다(섀도, 기사·요약을 버리지 않는다).
- 상속 자리(`data-tg`·`data-news`·`data-summary`·`news-head`)는 수량의 글자 전부가 같은 조상 안일 때만 — 경계에 걸치면 「표식 오류」.
- 글에서: `p[data-summary=G]` 의 **요약 원문 앞부분**만 G 목록을 물려받는다. 연결 한 문장은 확장기가 이스케이프해 표식을 받지 않으므로 U(확인함). 블록의 한국어 제목(`p.news-head`, 캡션 `.sub` 제외)은 분류기가 G 목록과 대조한다(설계는 확장기가 `data-src=news` 를 찍는 것 — HTML 을 바꾸지 않고 같은 대조를 한다). 직접 쓴 블록은 숫자마다 `data-src="news"`(가장 가까운 바깥 `data-news`), 블록 밖은 `data-src="news:<guid>"`. 단위 없는 31 이하 정수는 `article_common`.

## 5. 텔레그램 · 웹 리서치
- `span[data-tg=ID]` 안 수량 → 그 글의 원글 숫자 목록(같은 규칙, 이유 「기사 목록에 없음」).
- `data-src="web:<source_id>"` → 그 cycle 기록의 `sources[].snapshot`(`research/us/evidence/<sha>`), sha256 이 이름과 같을 때만. 일간은 글의 `data-research-cycle`(`--cycle` 과 다르면 사용 불가), 뉴스 글은 같은 날 커밋된 `posts/D.html` 의 그 속성. cycle 기록의 `market`·`report_date` 가 다르면 사용 불가.

## 6. 제외
X-코드(§2.1) + 작성자 선언 `data-nx="enum"` 하나뿐 — 99 이하 정수, 세는 말(종·개·가지·곳·명·건·차례), %·%p·bp·금액·배·소수점·천 단위가 있으면 「선언 무효」(U). `level` 선언은 없다(어림선은 `|lvl`). 선언은 건수와 목록을 기록에 싣는다.

## 7. 확인 불가 · 참고 2주 · 수정 이력
### 7.1 U 이유(닫힌 분류)
표식 없음 / 표식 오류 / 자료와 다름 / 칸 없음 / 칸 무효 / 기사 목록에 없음 / 목록 없음 / 발췌에 없음 / 코드 블록(표식 없음) / 선언 무효. **기본값**: `config/prepub_gates.json` 에서 `required: false`, 확인 불가는 위반이 아니라 `sources` 집계다(게이트 상태 pass — 기록 판정·`verified`·`numbers` 에 손대지 않는다). 칸 합 위반·입력 오류는 exit 2 → 판정 불가 → 알림 「숫자 출처 검사 못 함」. **적용일 `numsrc.EFFECTIVE` 는 자리표시 `2099-12-31`** — 병합 뒤 첫 발행일로 바꾼다(그 전 글은 not_run, 뉴스 글 기록·알림 대상도 이 날부터).

### 7.2 기존 게이트
`check_numbers` 표 층·위임 차단·토크나이저·종료 코드는 그대로(trace 는 부산물). `config/number_audit.json` 은 바꾸지 않는다 — 문장 층의 「11/21 block 전환」은 하지 않고 warn 에 둔다.

### 7.3 수정 이력 — 문장 단위(3회차 #11 뒤 사용자 승인 판)
- 숫자별 자리 추적(removed·reref·moved)을 버렸다. **첫 판에서 U 였던 수량마다** 최종본에서 셋 중 하나: **고쳐서 확인**(이제 U 가 아닌 칸) / **문장째 사라짐** / **그대로 확인 불가**.
- 대응: (구역, **값 수량**을 `#` 로 가린 문장 글 — 날짜·이름 X-코드 글자는 그대로) + 문장 안 몇째 수량. 가린 문장이 첫 판에 둘 이상이거나 최종본에 둘 이상이면 그 수량들은 **이력 확인 불가**(「변경 없음」으로 적지 않는다).
- 첫 판은 최종 기록의 필수 입력: 루틴이 게이트를 처음 돌리기 전 초안을 `<workspace>/numsrc_first.html`(뉴스 글 `numsrc_first_news.html`)로 복사하고 `run_gates.py --first-html` 로 넘긴다. 게이트가 같은 입력으로 다시 분류한다. 없거나 canonical 의 시장·날짜가 다르면 `history: "unverifiable"` → 「수정 이력 확인 불가」.
- **기록에는 문장 글을 싣지 않는다**(지운 초안 문장은 공개된 적이 없다) — 건수와 사라진 수량의 인쇄 꼴(12개·20자)만.
- 시험: ① 「5%」 문단을 지우고 다른 문단에 같은 표식 5% → 문장째 사라짐 1 ② 「A 5%, B 5%」→「B 5%, C 5%」(긴 공통 문장) → 사라짐 2, 그대로 0 ③ 표식을 달아 고침 → 고쳐서 확인 ④ 같은 문장 둘 → 이력 확인 불가 ⑤ 첫 판 없음 ⑥ 다른 날·다른 시장 첫 판.
- 허용 수정 셋(표식 달기·칸 값으로 고치기·출처에 없으면 빼고 보고), 작성자 최대 2회. `ORCHESTRATOR.md` 「중복 수치 삭제」는 이 검사의 U 에 쓰지 않는다.

## 8. 기록 · 알림
- 게이트 `--json`: `{skipped, warnings:[], violations:[], sources:{counts, runs, detail, unknown_by, web_by, unknown(60·80자), unknown_total, unknown_all, declared, dv_list, history, history_why, first_sha256, cycle}}`.
  - `unknown_all`(2026-11-27): 확인 불가 숫자 **전부**(개수 상한 없음, 길이 == `unknown_total`), 글 순서(본문 흐름 → 제목·메타·대체 문구; 배열 자리가 순번). 행 `{n: 인쇄 꼴, s: 가리지 않은 문장(공백 정리, 300자 넘으면 299자+…; 표·코드 블록이면 그 블록 글), why, w: body|title|meta|alt, t: 1=표·코드 블록}`. 출력만 — 판정·건수·`unknown` 은 그대로, 기록기는 경로만 가리고 옮긴다(꼴이 다른 행은 빼되 판정 불가로 바꾸지 않는다). 최종본에서만 만든다(첫 판 문장은 싣지 않는다).
- `record.py`: 설정의 `result: "sources"` 갈래가 `sources` 로 옮긴다(`numbers` 와 섞지 않는다). **합을 다시 센다** — 배타 칸 합 == total(두 층), history 꼴; 어긋나면 판정 불가. `optional_argv` = 값이 있을 때만 붙는 인자(`--tg`·`--cycle`·`--first`). `repo_paths('us-news') = scripts·config·research/us·posts` — 설계의 `news` 는 뺐다(`.gitignore` 의 `/news/` 때문에 임시 index `add -A` 가 통째로 실패한다, 구현 중 발견).
- `prepub_view.recorded()`: `sources`(검증한 사본)·`sources_bad`·`sources_gate`. 표시: sources 있음 → 「숫자 N개 = 자료로 확인 a · 어림선 l · 기사와 일치 b · 텔레그램 글과 일치 g · 검색 발췌와 일치 c · 세지 않은 숫자 x · 확인 불가 d」(0 이어도 전부, 합 확인) + 내역 줄 + 이유 + 확인 불가 앞 8개 + 「프로그램이 보지 못하는 것: 숫자의 주어·방향, 기사 자체의 오류」 / `sources_bad` → 「숫자 집계가 맞지 않아요」 / 게이트가 not_run·indeterminate → 「숫자 출처 검사 못 함」 / 게이트 항목 없음(옛 기록) → 옛 숫자 줄 그대로. 「검증 완료」를 U=0 에 묶지 않는다(`fully_verified`·`fingerprint`·`anomalies`·`clean` 은 그대로). **건별 알림에서 분량·문체 경고 줄을 뺐다**(11/20 사용자) — 판정·기록·실패 표시는 그대로.
- us-news: `config/prepub_gates.json` `markets["us-news"]`(STEP 3.5 의 손 게이트 + 새 게이트), `prepub_view.RECORD_TARGETS`(세션 감시 `TARGETS` 는 us·kr 그대로 — 뉴스 글은 미발행 감시 없음), `publish_watch.WATCH_PATHS` 에 `news`, `_target_of_any`·`verify_publish` 는 `RECORD_TARGETS`. 뉴스 글은 `numsrc.EFFECTIVE` 이후만 대상(그 전 글이 전체 재계산에서 「기록 없음」 경보가 되지 않게). `digest.py` 는 sources 가 있으면 「숫자 N개 중 확인 불가 d개」.

## 9. 사각지대(남은 것)
맞는 값·다른 주어(알림 문구로만 막는다) · 「검색 발췌와 일치」는 자기 메모 대조일 수 있다 · 영→한 숫자 대조 오탐은 섀도로 잰다 · 작성자 출력 +약 25%(표식) · 차단으로 가면 숫자를 덜 쓸 수 있다(편당 숫자 수와 문장째 사라짐을 2주 함께 본다) · 상태 칸 없는 파일(지표 원본·장중·움직인 종목)과 macro.json 은 2주 U 를 늘린다 · US 글의 `apply_readability`·`apply_colors` 는 문단 안 `data-ref` span 을 보존한다(시험 `test_markers_survive_publish_transforms` — `apply_colors` 는 표 칸 class 만 만진다). check_readability·check_style 을 지난 뒤의 생존은 일본 일간에서만 확인했다.

## 10. 확인 못 함
매체 약관 · `web_session` 스냅샷이 원 바이트인지 · `check_auction` 이 span 든 칸을 읽는지(입찰 표 렌더러 표식은 이번에 넣지 않았다 — 표가 U 「코드 블록」) · 영→한 대조의 실제 오탐률(Actions 첫 수집 뒤) · 수집 숫자 목록은 US 만 쓴다(`fetch_telegram.py --market kr` 은 쓰지 않는다 — 2차).


## 2026-11-21 — 어림선은 따로 센다

사용자: 「7,000선」 같은 어림선은 필요한 표현이다(좁히지 않는다). 그래서 `|lvl` 대조 규칙은 그대로 두고, 맞으면 `data` 가 아니라 배타 칸 `level`(알림 「어림선」)로 센다 — 그 확인은 자릿수 범위(7,000선 ⇐ 7,000~7,999)뿐이라 「자료로 확인」에 섞으면 신뢰를 부풀린다.

## 11. codex 구현 검토 1회 반영(2026-11-21)
- **표식이 표 대조보다 먼저**: 수량이 표식 안이면 개수·겹침·경계·칸 유효성을 먼저 본다. 깨진 표식·없는 칸을 가리키는 표식은 표 칸이 맞았어도 U. 맞는 표식이 표 칸에 있으면 T(표식 쪽 내역은 세지 않는다).
- **연구 원장 칸도 스키마 표로만**: `research_ledger.validate` 가 값·단위·관측 시각을 함께 검증하는 자리 — `event.expectations[n].value`·`event.actual.value`·`event.reactions[n].before|after` — 만 칸이다. 그 밖의 숫자 잎은 칸 없음, 단위가 닫힌 표 밖이거나 관측 시각이 없으면 칸 무효, 관측일이 글 날짜와 다르면 stale. 이름 없는 목록 항목은 자리 번호(`[0]`)로 가리킨다.
- **`dv:gap` 의 둘째 칸은 원장의 명시적 문턱 칸만**(`facts.RL_THRESHOLDS`). 지금 원장 꼴에는 숫자 문턱 칸이 없다(문턱은 무효화 조건 글에 있다 — 11/21 원장 196행에 숫자 잎 0개) → gap 은 늘 U(fail closed).
- **enum 선언은 배율(천·만·억·조, K·M·B)이 붙으면 무효**.
- **어림선 `|lvl` 은 부호까지 본다** — 「-7,000선」은 양수 칸에 맞지 않는다. 글 CLI 출력도 어림선 칸을 싣는다(칸 합 == 총수).

## 12. codex 구현 검토 2회 반영(2026-11-21)
- **어림선은 표 칸에서도 `level`**: 표 대조가 맞은 칸이라도 맞는 `|lvl` 표식이 있으면 `table` 이 아니라 배타 칸 `level` 로 센다(§11 첫 항목의 예외 — `|lvl` 없는 맞는 표식은 그대로 T). 내역(`lvl`·`stale_refs` 등)도 표식 쪽 것을 그대로 센다.

## 13. main 의 1a(자료 누락 차단) 위에 붙이기(2026-11-22)

병합하려니 main 이 1a 1단계를 받아 `verification/record.py` 를 1a 전 blob(65c9890c)으로 **고정**해 두었다 — 스위치(`inputs.EFFECTIVE`)가 꺼진 동안 판정이 1a 전과 같다는 근거였다. 숫자 출처의 기록 몫이 바로 그 파일에 있어서, 사용자가 셋 중 「고정 풀고 붙여」를 골랐다(나머지: 바깥 단계로 빼기 · 1a 를 켤 때 같이).

- **1판 `record.py`**: 숫자 출처 몫(`result: sources`·`optional_argv`·ctx `first_html`·`contested`·us-news 경로)만 더한 판(blob 9b6e6aaa). 바이트 고정 시험은 **같은 결과 시험**으로 바꿨다 — 1a 전 blob 을 git 에서 꺼내 불러, 실제 설정의 us·kr 검사기 전부(숫자 출처 제외) × 출력 일곱 꼴에서 `_argv`·`_classify`·기록 칸·`_inputs`·`_mask`·`repo_paths` 가 같다(`test_switch_off.py`).
- **2판 `record2.py`·`_main2`**: 같은 몫을 옮겼다. 다른 점 하나 — 집계가 어긋나면 1판은 판정 불가, 2판은 미완료. 둘 다 `required: false` 라 글 판정에 들지 않는다.
- **자료 분류표**: `us-news` 갈래를 새로 넣었다. 필수 검사가 읽는 셋(`news/{date}.json` gate · `<tg>` gate optional writer-산출 · `<contested>` gate writer-산출)과 나머지 작업 공간 `unused` 한 줄. `contested` 를 파일 뿌리(`inputs.ROOTS`·`FILE_ROOTS`)에 더했다. 숫자 출처 검사는 두 갈래 모두 `inputs: []`(참고 검사 — 없는 자료는 숫자를 「확인 불가」로 센다). US 쪽의 새 파일 `news/numbers/*`·`telegram/numbers/*` 는 기존 `news/*.json`·`telegram/*.json` unused 줄에 든다.
- ~~**1a 를 켜기 전 할 일**~~ (2026-11-22 해결, 아래): `news/{date}.json` 은 수집 도장이 없다(`stamp_collect.STEP_OF` 에 없음). 켠 날부터 US 뉴스 글이 `unstamped` 로 미완료가 되지 않게, 켜기 전에 도장을 붙이거나 생산자를 다시 정한다.
- **2026-11-22 뉴스 수집 도장**: `fetch_news.py` 가 `collect` 칸을 쓴다 — 요약 전 첫 저장은 failed(running), 끝난 저장은 읽은 RSS 피드(기본·새 매체)가 하나도 없거나 기사가 있는데 요약 0건이면 failed, 그 밖은 ok(피드 몇 곳 실패·요약 일부 실패는 detail). 「읽은 피드」는 응답의 **루트 요소**가 rss·feed·RDF 이고(expat 로 첫 시작 태그만 본다 — `feed_root`) **기사가 한 건 이상 뽑힌 것**이다(`rss_read`, 2026-11-22 사용자 결정 — 구현 검토 1-3회차에서 「이 응답이 진짜 피드인가」가 세 번 뚫려, 검사를 더하지 않고 질문을 「기사를 받았는가」로 바꿨다). html 루트의 점검 페이지는 안에서 `<item>` 이 뽑혀도 아니고(2회차 #3), rss 루트의 채널 없는 오류 문서·기사 전에 잘린 응답은 기사가 없으니 아니다(3회차 #3). 잘렸어도 기사가 뽑힌 응답은 센다 — 기사를 실제로 받았다. **받아들인 대가**: 형식이 멀쩡한 빈 피드도 세지 않으므로 51개 피드가 모두 정말로 비어 있는 날은 failed 로 찍힌다(11/22 일요일 실측: 51개 모두 기사 5건 이상). **알려진 한계(검사를 더하지 않는다)**: 「기사가 뽑혔다」는 기존 파서(`us.news.parse_feed`, 정규식)가 낸 것이다 — rss 루트의 오류 문서가 주석·CDATA 안에 `<item>…<link>…</item>` 을 담고 있으면 기사 1건으로 세진다(그 행은 도장과 무관하게 지금도 수집된다). collect 칸이 **있는데** 게이트가 통과시킬 끝난 도장(형식·status ok·as_of=report_date=받으려는 날(3회차 #4 — 파일 안 두 날짜가 함께 옛 날이면 게이트는 stale 인데 동결되던 길)·required_ok·missing 없음·empty 가 items 와 맞음)이 아닌 판은 동결하지 않는다(`stamp_unfinished` — failed·null·반쪽 도장, 구현 검토 2회차 #4). 맨 위에 이 수집기가 쓰지 않는 칸(ok·error·status·complete·missing·pending — 게이트의 옛 칸 판정이 보는 것)이 있는 판도 다시 받는다(4회차 #4). 칸이 없는 도입 전 파일은 그대로 동결. **이미 알던 한계(4회차 #2, 1a 공통)**: 장부의 written 판정은 `collect.collected_at ≥ 실행 시작 시각` 이다 — 남아 있는 옛 파일의 시각이 새 실행의 시작보다 뒤로 찍혀 있으면(실행기 시계가 거꾸로 간 경우) 단계가 실패해도 written 이 된다. 뉴스만의 것이 아니라 `market_data.json` 도 같다(설계 검토 1회차 #2 「같은 초」와 같은 갈래). **1a 를 켜는 날 할 일(3회차 #1, US 일간과 공통)**: 루틴이 작업 공간으로 자료를 복사할 때 `_collect_status.json` 을 함께 가져오지 않는다(`.claude/ORCHESTRATOR.md` 초기 복사·재개 절차) — 그대로 켜면 정상 수집분도 `unstamped`. 장부: `STEP_OF['us']['news/{D}.json'] = 'news'`(워크플로 단계 id `news`), 동결된 날은 `MAY_KEEP` → kept. `run_gates` 는 `--contested` 를 us-news 밖에서 거절한다(exit 2). KR 은 바꿀 것이 없다 — KR 기록의 뿌리(`kr/data`·`--tg`·`--stance-next`)에 쟁점 분석 파일이 놓이지 않는다(이력은 `data/contested/kr/`). codex 설계 검토 1회차에서 거절한 것: 같은 초에 시작한 재실행(1a 공통의 초 단위 시각 비교 — Actions 에서 일어날 수 없다), 도입 전 동결 파일에 칸이 없는 것(1a 를 켠 뒤 글이 읽는 파일은 새로 수집된 날의 것), 일본어판의 한 번 재조립(파일이 실제로 다시 쓰일 때만).
- **알림 정답표 12건**(`prepub_v1_golden.json`)을 다시 만들었다 — 바뀐 줄은 분량·문체 힌트(「볼 것」의 [검토 권고]·[참고])와 머리의 「검토 N건·참고 N건」뿐임을 줄 단위로 대조했다.

## 14. 2026-11-27 숫자는 코드가 채운다 — US 일간 1차

설계 v2.1(codex 설계 검토 2회, 세션 작업 공간 `us_design_final.md`)의 1차 열을 구현했다. **스위치 하나**: `numsrc.FILL_EFFECTIVE`(자리표시 `2099-12-31` — 병합 뒤 첫 발행일로 바꾼다). 그 전 글은 채우기·검사 모두 지금 판정 그대로다(정정기 재검사·us-news 포함).

- **채우기** `scripts/fill_numbers.py` → `us/fill.py`: `data-ref` span 안 수량 하나를 칸 값으로 다시 쓴다(쓴 글자는 모양·대조만). half-up 한 번(`Decimal(repr)`), 부호를 썼으면 칸 부호, `|abs` 는 음수 칸에만, 0 이 아닌 값이 0 이 되면 되돌림, `|lvl` 은 쓴 유효 자리로 내림, 단위는 `Fact.units`·`conv` 안, 배율 사슬은 채우지 않는다. 쓴 값 ≠ 채운 값은 덮지 않고 `fill_report.json` `problems`(exit 1). stale 칸은 `<span data-asof="D">(M월 D일 기준)</span>` 을 숫자 바로 뒤에(표 칸 안은 찍지 않는다 — 표는 기준일 열과 `check_numbers`). 제목·og 설명은 meta.json `title_refs`·`summary_refs` → `<title data-refs>`·og:description `data-refs`(JSON-LD 설명도 같이), meta 설명은 채운 h1 에서 다시 만든다. 이름표 없는 제목은 채우지 않는다(warn 구역).
- **구역** `config/number_fill.json` + `us/zones.py`: 최상위 섹션의 h2 제목 앞부분으로 찾는다(id `read-N` 은 순번이라 쓰지 않는다 — 렌더를 바꾸지 않았다). block = 오늘의 장(세계 지수)·주식(세계 지수·업종)·섹터 기간별 수익률(업종)·채권(금리)·FX(환율)·원자재·트렌드 유닛 점검(펀드 점검판). 나머지·헤드라인 카드·제목은 warn.
- **검사**(막는 판, `Inputs.blocking`): 글을 따로 다시 푼다(채우기 서식기를 불러 쓰지 않는다 — `_strict_ok` 를 따로 짰다). 위반 = 어디서나 칸 숫자의 자료와 다름·표식 오류·칸 무효·기준일 없음, block 구역의 표식 없음·코드 블록(표식 없음)·**칸 없음·선언 무효**, removed 에 없는 삭제, 본문에 없는 제목 이름표. 기사·텔레그램·발췌 대조는 막지 않는다(그대로). 한글 개수(`numsrc.korean_quantities`, `runs == []` 라 숫자열 불변식 밖)와 기간 이름 X-코드(N주·N개월·N년·N거래일 전)는 막는 판에서만 켠다. `data-nx="set"` 은 `data-falsifier`·`data-macro-group` 안에서만(밖은 선언 무효), 대조 없이 `declared_set`.
- **지운 숫자**: `numsrc.fates` 가 첫 판의 확인 불가 **와** `data-ref` 숫자를 `history` 와 같은 문장 단위로 따라간다(`first_unknown` 등 기존 열쇠는 그대로). gone → `removed`(숫자 + 원래 문장 앞 40자) 필요, ambiguous → 그 숫자가 최종본 어디에도 없을 때만. `--removed`(기본 `<datadir>/removed.json`, 없으면 빈 목록, 꼴이 다르면 exit 2). 첫 판이 없으면 따지지 않는다(이력 unverifiable 그대로).
- **기록**: 위반이면 exit 1 → `record.py`·`record2.py` 가 fail 로(막는 판이 아닌데 exit 1 이면 지금처럼 판정 불가). `sources` 에 `fills`(ref·asset·group·field·date·value·text, 검사가 다시 푼 값)·`removal`(건수와 숫자 인쇄 꼴만)·`zones`·`declared_set`. `config/prepub_gates.json` us 항목 `required: true`.
- **종가 비교**(알림만) `us/close_check.py`: 이력 행에 `dates`(자산별 관측일), 수집기 `close_check_step` 이 어제 행과 같은 날짜 일봉을 견준다(지수·업종·주가, |차| ≥ 0.005). 관측일 **이후** 봉(그날 포함)에 배당·분할이 있으면 건너뛴다. 결과 `data/history/close_check.jsonl` + `::warning::`, 그 값을 쓴 글은 최근 14일 `verification/us/*.json` 의 `fills`, 기록 없는 글·fills 없는 기록은 「조회 불가」.

**설계와 다르게 정한 것**: ① `removed` 의 원래 문장은 기록·위반 줄에 싣지 않는다(§7.3 — 공개된 적 없는 첫 판 문장). ② block 구역의 칸 없음·선언 무효도 위반(빈 칸 이름표로 block 구역을 지나가지 않게). ③ 기준일 없음을 검사 위반으로(채우기만으로는 수리 뒤 지워진 기준일을 못 잡는다). ④ 제목 이름표를 `title_refs`(제목)·`summary_refs`(og 설명) 둘로 나눴다. ⑤ 배당·분할은 「그 봉」이 아니라 「그 봉 이후」(auto_adjust 가 뒤의 배당으로 앞 종가를 다시 조정한다). ⑥ 기간 이름 X-코드를 더했다(설계 §4 ④ 가 세지 않는다고 했지만 문법에 없었다 — 11/25 시운전에서 block 구역 위반 24개가 이것). ⑦ 정정기(`review/corrector.py`)에 이 검사를 넣는 일은 하지 않았다(1차 목록 밖).

## 15. 2026-11-28 구역별 켜기 준비(US 1.5차)

사용자 「구역별로 진행」(11/28). 11/27 글(ee21bcd, 스위치를 켰다고 가정한 첫 실측 — 작성자 지시가 「block 구역 숫자 전부에 칸」으로 바뀐 첫 글)의 가상 위반 95건을 건마다 갈라, 검사기·칸 쪽 원인을 먼저 고쳤다. 스위치(`FILL_EFFECTIVE`)는 그대로 꺼짐 — 켤 구역은 사용자에게 먼저 알린다.

- **기간·방법 설명 숫자**(막는 판만): `(N거래일)`·`최근|직전|지난 N거래일`·`N거래일로는`·`첫 N분`·`N분의 M`. 11/25 시험이 센 값으로 셌던 「(504거래일)」은 「최근 2년」의 창 길이라 기간 이름으로 돌렸다. 「9거래일째」「지수 3개」는 그대로 센다.
- **칸 밖 단위**: 채우기가 `</span>` 바로 뒤 단위를 칸 안으로 옮긴다(11/27 4건). 빈칸이 끼면 옮기지 않는다(표식 오류).
- **칸 넓히기**(11/27 에 쓰인 꼴만): 업종 기여도 행, 국면 규칙 상수, 장중 `id:`(collect 도장, 1차가 2차로 미룬 이유 「상태 칸 없음」이 사라짐), 선물 밤사이 고저, 위치 문구 숫자(share_pct·days, 「날이|날은 N일」은 날짜가 아님 — 채우기는 표식 앞 문맥으로 같은 규칙), 상관계수, 5y5y. 펀드 점검판 rel_3m %p 오판도 함께 고침.
- **무인 정정기 재검사**: 스위치 뒤 US 글만 `check_number_sources --correction`, 비교 열쇠 = 「종류 [구역] 숫자」(문장 뺌), 원본 허용 목록에도 넣는다.
- **첫 판 없음 = 위반**(막는 판 발행 경로). 정정 경로는 첫 판을 보지 않는다.
- 결과: 11/27 모의(채우기 → 검사) 위반 **68, 전부 작성자가 칸을 안 단 숫자**. 그 가운데 칸이 아예 없는 것 — 2s10s 전 거래일·1주 전 수준과 변화(깊이 2 계산), 지수 전일 종가, 관측값 개수 — 은 작성자가 빼고 `removed` 에 적는다.
- 알던 한계: 정정 기준선에 남은 위반 숫자 자체를 고치는 정정은 거부되어 사람에게 올라간다(켠 뒤 발행본은 위반 0 이라 보통 기준선이 비어 있다).
- codex: 설계 3회(1·2 terra NOT OK → 3 sol OK), 구현 2회(1 NOT OK — 정정기 허용 목록·지시문 예시 → 2 OK).

**켬(2026-11-28 사용자 「그 셋을 켜」)**: `FILL_EFFECTIVE='2026-11-30'`, block 구역 = 섹터 기간별 수익률(업종)·FX(환율)·원자재 — 11/27 글 모의에서 남은 칸 없는 숫자 0·2·5건이고 전부 칸이 있는 숫자다. 오늘의 장·주식·채권·트렌드 유닛 점검은 warn(남은 8·18·24·11건, 금리·주식·세계 지수에는 스키마에 칸이 없는 숫자가 있다). 칸을 단 숫자의 자료와 다름·표식 오류·칸 무효, 첫 판 없음, removed 누락은 모든 구역에서 막는다.

## 16. 2026-11-28 KR 마감브리프 — 숫자는 코드가 채운다 KR 1차(스위치 꺼짐)

설계 v2.1(세션 작업 공간 `kr_design_final.md`, codex 설계 검토 2회)의 1차를 구현했다. 틀은 §14·§15 그대로 — 여기에는 **US 와 다른 것만** 적는다.

- **스위치는 따로**: `numsrc.KR_FILL_EFFECTIVE`(지금 `2099-12-31` — 꺼짐). `numsrc.fill_effective(market)` 가 시장마다 고른다(us-news 는 None — 막는 판 없음). 꺼진 동안 `fill_numbers.py --market kr` 는 아무것도 바꾸지 않고, `check_number_sources.py --market kr`(`config/prepub_gates.json` kr 목록, 필수)은 위반 없이 집계만 기록에 싣는다 — 작성자가 block 구역에 칸을 다는 비율을 실제 기록으로 재는 기간이다.
- **칸 풀이기** `scripts/kr/facts.py`: 별칭 14개(`km`…`ksec`), 스키마 표에 없는 경로는 칸 없음. KR 에서 다른 상태 규칙 — 수급 행 날짜가 관측일이고 그 시장이 잠정이면 `Fact.note = '당일 잠정'`, 월값(`YYYY-MM`, 기준금리와 그것이 든 기대 스프레드)은 stale·「(M월 기준)」, `kr_session` 은 `collect.missing` 에 오른 행만 무효(11/26 ES·NQ), 목록형 파일(`kt`·`kx`·`kn`·`kq`·`kte`)은 `_collect_status.json` 도장(그날 ok·해시 일치)이 있어야 칸. `dv:count` 짧은 꼴 `count(ksec:1D,>0)`(= `count(ksec:sectors,1D,>0)`), `dv:sum(kf:KOSPI.foreign,N)`.
- **수집기**: `kr_industry`·`kr_stock_moves`·`kr_technical` 에 곁 기록 도장(`collect_kr_data.list_collect`·`technical_collect` — 기술 지표는 마지막 봉이 그날이 아니면 `stale:<이름>:<날짜>` 로 partial), 섹터 막대 값을 `kr_sector.json`(`kr/sectors.sector_json`, 못 잰 기간은 싣지 않고 결측으로). `stamp_collect.REGISTRY`·`STEP_OF` 에 넣었고, 발행판 동결은 `kr/data/*.json` 이라 그대로 덮인다(`versions_kr.is_dateless`). 도장이 생기기 전 날(11/26·11/27 판)의 그 칸들은 무효다.
- **채우기**(`us/fill.py` 의 고리를 시장 인자로 — 설계 §1 의 `common/fill.py` 로 옮기기는 하지 않았다): 원화 조·억 사슬(「1조645억원」, 억 부분 쉼표는 쓴 대로, 억원 단위 반올림), 「(당일 잠정)」은 문단마다 첫 잠정 칸 뒤 한 번(표 칸·제목 제외, 멱등 — 코드가 찍은 span 은 지우고 다시 찍고, 칸 바로 뒤 손으로 쓴 같은 글자는 코드가 맡는다), 월값 「(M월 기준)」.
- **검사**: 표 네 개는 `kr.number_audit.audit(trace=)` 가 칸을 가른다 — 위반 없는 표의 소유 칸과 위임된 펀드 블록이 T(표 단위로 가른다: 한 표에 위반이 하나라도 있으면 그 표 칸 전부 T 아님 — 그 위반은 `check_numbers` 가 막는다). 붙여 넣는 섹터 막대(`div.spf-grid`)는 그날 `kr_sector.html` 이 글자 그대로 실렸을 때만 T. `<details data-provenance>` 안 숫자는 KR 에서만 block 구역이어도 warn(US 는 지금 그대로). 「당일 잠정 표지 없음」은 기준일 없음과 같은 갈래의 위반(그 칸의 문단에 코드가 찍은 `data-note` 가 없으면). 첫 판은 canonical 이 `/kr/posts/` 인 것만. 표지 셋은 첫 판 짝짓기 열쇠에서 뺀다.
- **경로**: KR `--datadir` 는 레포 `kr/data` — 첫 판(`--first-html`)·`removed.json`(`run_gates --workspace` → 검사기 `--removed {workspace}/removed.json`, `optional_argv`)·`fill_report.json` 은 워크스페이스에. 무인 정정기는 스위치 뒤 KR 글에 발행 커밋 자료로 `--correction` 재검사를 더한다(US 와 같은 함수).
- **실측(스위치를 켰다고 가정, 첫 판 = 발행본)**: 11/26(851cc7fa)·11/27(c385c2a8) 글 — 칸이 없어 위반은 「표식 없음」 119·134 와 「코드 블록(표식 없음)」(기술적 레벨 표 등 지도 밖 표) 13·16 뿐. 끈 판은 11/23-11/27 다섯 편 모두 exit 0(위반 없음). **칸 단 모의**(어림 — 발행본 숫자를 그 모양으로 맞는 자료 칸에 감쌌다. 후보가 여럿이면 그날 값·별칭 순으로 하나를 골라 절반쯤은 어림이다): 135·139개를 감싼 글에서 채우기는 글자를 하나도 바꾸지 않았고(기준일 9·8, 잠정 표지 3·7, 11/27 은 범위 「3~6%」의 앞 숫자에 잘못 단 칸 하나를 모양 위반으로 되돌림), 거짓 「자료와 다름」·「칸 무효」·「기준일 없음」·「표지 없음」은 0, 남은 위반은 모의가 감싸지 못한 숫자 46·47(기술적 레벨 표·전일 등락 등). 조판(`apply_readability`) 뒤 다시 채워도 바이트가 같고, KR 게이트 목록 전체가 발행본과 모의본에서 같은 판정이다.
- **설계와 다르게 정한 것**: ① 채우기 고리를 `common/fill.py` 로 옮기지 않았고 `kr/number_sources.py` 도 따로 두지 않았다(`us/fill.py`·`us/number_sources.py` 에 시장 인자). ② 표 칸 T 는 칸 단위가 아니라 표 단위. ③ 섹터 막대 「그날 파일 글자 그대로면 T」는 설계에 없던 규칙(막대 숫자 칸은 2차라 그 사이를 막는다). ④ 계산 근거 warn 은 KR 만. ⑤ `kr_sector.json` 은 입력 분류에서 writer(검사기 inputs 는 비운다 — 비-코어 수집 실패가 발행을 막지 않게). ⑥ 작성자 문턱 `data-nx="set"` 의 KR 자리는 무효화 문단·가설 행뿐 — 기술 시나리오 문단에는 표식이 없어 넣지 않았다.
- **빈 곳**: KR 텔레그램에는 숫자 목록(`kr/data/telegram/numbers/`)이 없어 `data-tg` 숫자는 「목록 없음」으로 센다(막지 않는다 — 11/26 끈 판의 3건).
- **알던 한계**: 「3~6%」처럼 범위의 앞 숫자에만 칸을 달면 검사기는 범위 단위를 물려받아 통과로 보지만 채우기는 단위 없음으로 되돌린다(US 와 같은 파서 — 채우기가 막는다). 칸을 잘못 고른 것(11/27 모의의 0.34조원 ↔ 수급 칸)은 값이 같으면 잡지 못한다 — 설계 §6.1.

**켜는 법**: 끈 채 몇 편의 기록(`verification/kr/<D>.json` 의 `sources.zones`)으로 block 구역의 칸 비율을 본 뒤, 사용자에게 알리고 `numsrc.KR_FILL_EFFECTIVE` 를 첫 막는 글 날짜로 바꾼다(작성자 지시문·KR_ORCHESTRATOR 의 조건문이 같은 이름을 본다). 켜는 날부터 KR_ORCHESTRATOR (b)·(c) 의 문장 수기 대조가 빠진다. 구역은 `config/number_fill.json` `markets.kr`.

## 17. 2026-11-29 US 뉴스·산업 글 — 숫자는 코드가 채운다 3번째 보고서(스위치 꺼짐)

근거: 뉴스 글 정정 커밋 중 숫자 사고 둘 — A. 11/17 월요일 기사 문단 뒤 연결 문장의 화요일 WTI 시세(fa1d090f), B. 11/19 수집
요약 「980만 주」(813억 달러 ÷ 83달러 ≈ 9.8억 주, 2de0b94a). codex 설계 검토 4회(1·2 terra, 3·4 sol high)에서 DESIGN OK.

1. **연결 문장 숫자** — `news_expand.summary_violations(link_quantities=)`(필수 게이트 `check_news` 한 곳). 켜는 범위는
   `--market us` + `--date` ≥ `LINK_QTY_EFFECTIVE`(2026-11-23)뿐 — 11/20 까지 US 옛 글 18편(25문단)과 KR 뉴스(지시문이 아직
   수치 연결을 허용, 11/06-18 6문단)는 다시 검사돼도 판정이 그대로다. 수량 = `numsrc.quantities(붙은 부분, fixed_terms)` 중 X-코드 아닌 것.
   사고 직전 판 `fa1d090f^` 3문단이 걸리고 11/23-27 네 편은 0.
2. **요약 자릿수 의심** — 수집 단계(`fetch_news.scale_checks`, 이번 실행에서 새로 만든 요약만, 저장 전). 요약 수량이 목록에 없고
   목록에 갈래·통화(둘 다 없음 포함)·유효숫자열(2자리 이상)이 같고 지수만 다른 값이 있으면 본문과 함께 한 번 다시 요약
   (`news_summary.recheck_scale`, `usable_summary`·`in_band` 일 때만 바꾼다). 결과와 무관하게 기사에 `scale_check`
   `{status: changed|kept, before, after, list}` + notes 한 줄 + 아침 알림(어제 KST 수집 파일, `digest.scale_check_notes`, 고정 문구).
   **기사·요약을 버리지 않는다** — 11/23 MUFG 「30조8000억 엔」(맞는 요약)이 목록의 다른 수량 308억 엔과 같은 꼴로 걸린다
   (11/23-27 실측 1건). 목록만으로는 사고와 가를 수 없다. `carry_summaries` 가 `scale_check` 도 옮긴다.
3. **목록 쓰레기 값** — `article_numbers.strip_junk`: 시각 문자열(`2026-11-27T17:30:00Z` 의 「27T」 → 27조)·주소 구간만 공백으로
   바꾸고 뽑는다(EXTRACTOR v2, 앞 판에서 옮긴 항목은 v1 목록일 수 있다).
4. **산업 세 섹션** — 스위치 `numsrc.NEWS_FILL_EFFECTIVE`(2099-12-31). 켠 판에서만 `facts._md_news`(팩터 분해의 excess_pct·
   specific_pct·factors.*.contribution, 11/23-27 에 쓰인 꼴만 — `Book.news_slots`)와 시세 표 등락률 칸 대조(행의 한국어 종목
   이름 → `memory`·`ai_infra`·`mlcc` 자산 → 그 `pct` 칸, `number_sources.INDUSTRY_NAMES`). 구역 `config/number_fill.json`
   `markets["us-news"]`(산업 세 섹션 block, 나머지 warn). 끈 판 11/23-27 네 편 결과는 옛 코드와 바이트까지 같다.
   켠 판 재연: 「칸 없음」·「코드 블록(표식 없음)」 0, 자료와 다름 0, block 구역 표식 없음 14-24건/편(한글 개수 「세 종목」, 범위
   「3~6개월」의 3, 어림 「7%」, 「20거래일」) — **켜기 전에 작성자 지시문이 이것들을 다루게 하고 실제 글로 다시 잰다.**
   켜는 커밋은 셋을 함께: 날짜, `config/prepub_gates.json` us-news `check_number_sources` `required: true`, 루틴 채우기 단계.

## 18. KR 뉴스 글 (2026-11-30)

US 뉴스(§17) 위에 쌓는다. 실측(11/06-30 KR 뉴스 17편, 발행 커밋 자료):
- 제목 숫자 165 중 그 기사 요약에 없는 것 0(대조기 헛걸림 4 — 「36억 6천만」→「36억」 같은 버림 표기 2, 「0.50~0.75%포인트」 범위, 「3분의 2」 분수), 헤드라인 카드 45 모두 요약에 있음.
- 연결 문장 숫자 6문단(11/09-18, 값은 전부 그날 `kr_market_data` 와 같았다), 11/19 글부터 0. KR 수집은 발행일 기사만 남겨(`trim`) US 사고 꼴(다른 날 기사에 그날 시세)은 생기지 않는다.
- 수집 요약 ↔ 원문(11/23-30 95건 재수집): 맞음 90, 표기 차이 5(「1330선」→「1330원선」, 「다섯 가지」→「5가지」 등), 실제 오류 0, 자릿수 의심 0.
- 실제 숫자 사고는 둘 다 「요약에 있는 숫자를 다른 뜻·범위에 붙임」 꼴이다 — 11/06 제목 둘(9a92ffa5: 2년 합계 180곳을 「내년」에, 기금 몫 400억원을 「출연금」에), 11/16 텔레그램 칸 날짜(486e7b38). 값 대조로 못 잡는다. 발행 뒤 검토가 잡았다 — KR 뉴스 발행 전 codex 검토가 맞는 자리(별도 작업).

그래서 두 가지만 연다.
1. **수집 숫자 목록 + 자릿수 알림**(드러내는 장치): `fetch_kr_news.py` 가 US 의 `write_numbers`(→ `kr/data/news/numbers/<date>.json`, 요약 있는 기사만 — 요약 없는 기사는 `check_news` 가 글에 못 싣는다)와 `scale_checks(system=SYSTEM_KO_SOURCE, market='KR')` 를 쓴다. KR 은 매 실행 요약을 새로 만든다 — 아침 알림 키 `scale|kr|날짜|guid|상태` 로 한 번만(US 키는 그대로). 알림 줄은 「KR 뉴스 M/DD」, 못 읽으면 `SCALE_UNREAD_KR`.
2. **연결 문장 숫자 금지**: `news_expand.LINK_QTY_EFFECTIVE['kr-news'] = '2026-11-19'`, 작성자 지시문 두 곳을 「숫자 없이 잇는 한 문장」으로.

범위 밖: 제목·헤드라인 값 대조(틀린 적 0, 헛걸림만), 뜻·범위 묶음 오류, KR 뉴스 숫자 출처 기록(발행 전 기록 자체가 없다), 텔레그램 KR 숫자 목록, 확장 거부로 직접 쓴 블록(11/19-30 에 0).

## 19. US 주간 인사이트 (2026-12-01, 스위치 꺼짐)

설계 v5(계획 파일 `../plans/2026-11-27-숫자는-코드가-채운다.md` 「US 주간 설계 v5 (재구성)」, codex 설계 검토 5회 상한 → 사용자 「받아」)의
구현. 근거 사고: W46 「3거래일 연속」(원장 2)·바스켓 값을 세 종목에(7.22), W41 「10월 5일 하루 1.33%」(원장 +0.0037%), W37
「월요일인 2026-09-08」(화요일), W46 일별 기록 달러지수 이중 반올림(101.675003 → 101.67).

- **시장·스위치**: `us-weekly`, `numsrc.WEEKLY_FILL_EFFECTIVE = '2099-12-31'`. 날짜 = 집계 `end_date`(CLI 는 `--key` 만 받는다,
  `--datadir` 기본 `<repo>/data`). 끈 판의 `check_number_sources` 는 집계·「켜면 막을 것」(`sources.weekly.would_block`)·「경고:」만
  내고 exit 0, `fill_numbers` 는 글을 바꾸지 않는다. 옛 적용일(`numsrc.EFFECTIVE` 2026-11-23) 전 end_date 는 다른 시장처럼 건너뛴다.
- **칸 풀이기** `us/weekly_facts.py`: `wa:` 집계(지수·업종·환율·원자재·메모리·AI 인프라 `pct·start·end`, `basket_pct`, 금리
  `start·end·chg_bp`, `sessions`), `wi:` 진단(이례 `move·vol·z`, 관계표 bp·%p·%·상관, 업종 1·꼴찌, 포지션 `lev_net·lev_net_chg·
  nc_net·pct_3y`, 연준 `effr`·월물 `implied·bp_vs_effr·chg_1w_bp` — W39-W48 에 쓰인 꼴), `wl:<묶음>.<자산>.close|pct@D` 원장,
  `dv:streak·count·rank`. 상태: 집계 `key == KEY`·`complete`·`end_date` 형식, 진단 `key`·`end_date` 가 집계와 같음 — 어기면 칸 무효.
  **모든 칸의 관측일 = end_date(current)** — 주간 글의 날짜는 문장이 쓰고 E 가 대조하므로 「(M월 D일 기준)」을 찍지 않는다. 주 끝
  뒤 원장 날짜는 칸 무효, 원장 첫 행(앞 행 없음)·연속이 첫 행에 닿음은 칸 없음.
- **구역** `config/number_fill.json` `markets["us-weekly"]`: 다섯 서술 구역 warn, 「부록」 exempt. `data-research-summary` 블록은
  제목이 아니라 블록째 규칙에서 뺀다. 조립기 표·캡션은 `render_tables` 와 글자 대조(period_gate 와 같은 정규화)로 T.
- **막는 꼴**(`us/weekly_rules.py`, 켠 판의 violations — A 는 기존 칸 대조): **B** 바스켓 칸 문장이 일부 종목만 부르고 그중 제 값
  칸 없는 종목 / **D** 「N거래일 연속·째·내리 + 방향」, 절(숫자 사이 쉼표는 절이 아니다) 주어에 원장 별칭이 있거나 꾸밈말 없는
  「지수는·가·도」면 `dv:streak` 칸 / **E** %+방향, 숫자 앞 날짜(괄호 안 날짜는 기준이 아니다) + 별칭·조사 30자 안 또는 「하루 X%」
  + 문장에 별칭 → `wl:…pct@D`(D = 숫자 앞 마지막 기준 날짜). 숫자 앞 **어느** 날짜든 뒤에 범위 낱말(「(종가) 대비·부터·까지·이후·
  사이·에서·와·과·~」)이면 여러 날 수익률이라 뺀다. **C** 「X요일인 날짜」·「날짜 X요일」·「날짜(X)」(ISO·「M월 D일」, 해는 글 날짜에
  가장 가까운 해) — `period_gate.check` 의 인사이트 경로(US 주간만)에서 스위치와 무관하게 막는다.
- **알림**: 날짜 없는 「하루 X%」, 한글 수사 연속 거래일, 집합 주장(별칭+「만·뿐」, 별칭+「홀로」, 「유일하게」+별칭 — **날짜 있는 문장은 그날의 주장이라 뺀다**; 주식 = 지수+업종,
  통화는 강세 방향으로 견주고 달러지수는 뺀다, 문장에 이름이 나온 자산은 뺀다), 주간 값 칸 + 주 안 날짜 하나 + 「주간·이번 주·
  한 주·닷새·주 동안」 없음, 칸 없는 바스켓 값(문장에 「바스켓」), D 꼴인데 주어가 원장 밖.
- **반올림**: `weekly_insight._t_daily` 가 `DAILY_ROUND_FROM = '2026-W49'` 부터 집계 일별 계열 원값에서 half-up 한 번. 그 전 키는
  옛 꼴 그대로(옛 글 재검사에서 period_gate 가 표를 다시 그려 글자 대조하므로 — W40·W41·W42·W45·W46 달러지수 칸 5개가 바뀐다).
- **check_period**: 글에 `data-ref` 가 있고 `--insight` 가 있을 때만 `check_period.weekly_slots` 가 같은 풀이기로 칸을 풀어 **풀이기
  값**을 허용 집합에 더하고(쓴 글자가 아니다), 이름-수치 검사는 칸 자리를 건너뛴다(`period_gate.mark_slots`). 못 푼 칸은 위반 줄.
  칸 0개 글은 판정이 칸 이전과 같다(시험: 6c0c521d 판 period_gate 와 W37-W48 발행본·HEAD·KR 주간 결과 동일).
- **첫 판**: canonical `/weekly/<KEY>.html`(KR `/kr/weekly/` 아님). 삭제 추적은 문장 열쇠 단위 그대로 — 숫자를 둔 채 문장을 고치면
  그 숫자도 removed 에 「문장 고쳐 씀」(W46 정정 fa1d090f: 12.75%·9.84% 를 요구, 적으면 통과 — 시험).
- **배선**: WEEKLY_ORCHESTRATOR STEP 4 — 조립 → `weekly_<KEY>.first.html`(없을 때만 복사) → fill(본문 칸만 — 제목·설명은
  건드리지 않는다) → check_number_sources → check_period.
  꺼진 동안은 exit 와 무관하게 막지 않는다. `config/prepub_gates.json`·`record.py` 에는 넣지 않았다(주간은 발행 전 기록이 없다).

**실측(발행 커밋의 글·집계·진단·원장, 끈 판의 would_block)**: C 짝 W39-W48 8개(설계 「10개」는 W37·W38 각 1개를 넣은 수로 보인다),
틀림 0 — W37 발행본 1(「월요일인 2026-09-08」), HEAD 0. D 3문장 — W46 막힘(정정본 「2거래일」도 칸이 없으면 막힘, 칸 달면 통과),
W42 보도·W48 동일가중은 경고. E 발행 커밋 **17**, 924c0115(W41 정정) 판·HEAD 16 — 설계 실측 18 에서 W40 만기월물 하나를 뺐다(아래; 맨 「S&P」 별칭이 W46 2.35%·1.31% 를 잡는다).
날짜 없는 「하루 X%」 5문장(W40 금·W44 금·W45 셋)은 E 밖이고 알림 「하루 등락(날짜 없음)」, W45 「판단(10월 29일)」 7.141%·
「11월 3일 종가 대비」 3.124% 는 강제 없음. 17 가운데 원장 하루 등락을 그 자리로 반올림한 값과 같은 것 15, 다른 것 2: W41 1.33%(사고), W42 나스닥 2.15%(원장 -2.14499 → 2.14, 알던 한계).
W40 「브렌트 12월물 4.4%」(원장 근월물 +4.92%)는 만기월물이라 칸을 달아도 맞출 수 없는 강제였다 — 「자산 N월물」은 E 에서 뺀다(12/01). 칸을 못 만드는 강제 0. B: 바스켓 칸이 있는 글이 아직 없어 0, 칸 없는 바스켓 값 경고 발행
커밋 17줄. 집합 주장: 발행 커밋 1줄(W41 「소형주뿐」 — 기술 -0.52%·산업재 -0.41%, 참), HEAD 1줄(「산업재뿐」, 헛), W37 참(원·달러),
W38 헛. W42 「10월 15일 … WTI만」은 날짜 문장이라 뺐다.

**설계와 다르게 정한 것**: ① C 는 인사이트 경로(US 주간)에만 — W37 은 인사이트 이전 꼴이라 `weekday_mismatches` 순수 함수로
시험한다(KR 주간 판정 불변). ② 반올림 고침을 키(W49)로 가렸다(비교를 넓히지 않았다). ③ 끈 판에도 B·D·E 를 `would_block` 으로
센다(켜기 전 측정용, 막지 않는다). ④ E 는 기준 날짜가 있는 문장만(「날짜 하루 등락」) — 날짜 없는 「하루 X%」는 알림만. D 는 숫자로 쓴 꼴만 —
켠 판에만 세는 한글 개수(「두 거래일 연속」)는 알림(끈 판 would_block == 켠 판 위반, 시험).
⑤ 집합 주장은 날짜 문장을 뺐다(측정 근거: W42). **켜기 전 할 일**: 작성자 지시문(`period-report-writer`)에 칸 쓰는 법,
STEP 4 「막지 않는다」 문단 바꾸기, 발행 뒤 재검사(`review/style_pass._period_gates` 의 근거 폴더)에 원장 `data/history/market.jsonl`
이 있는지 — 칸 단 글부터 `wl:` 칸이 그 폴더에서 풀려야 한다.

## 20. KR 주간 정리 (2026-12-03, 스위치 꺼짐 — 집계 검산만 지금부터)

설계 v1.1(계획 파일 `../plans/2026-11-27-숫자는-코드가-채운다.md` 「KR 주간 (12/03)」, codex 설계 2회 FAIL 0)의 구현. 근거 사고:
W44 「외국인 매수 2거래일」(세션 원장 3 — h1·본문·설명, 016b1f14), W42 집계 주간 등락 -11.22%(원장 -14.46%, 3c082ebf),
W39 업종 세션값 9/23 가정용품 +162.28(64aaea2e), W47 「나눠 받았다」 46%(2de0b94a), W44 「금융만」·W39 「반도체뿐」(집합),
W37 주간 거래대금이 3일 합계(7a8ffb60).

- **시장·스위치**: `kr-weekly`, `numsrc.KR_WEEKLY_FILL_EFFECTIVE = '2099-12-31'`(`FILL_SWITCH`). 날짜 = 집계 `end_date`(CLI 는
  `--key` 만, `--datadir` 기본 `<repo>/kr/data`). 끈 판의 `check_number_sources` 는 집계·「켜면 막을 것」·「경고:」만 내고 exit 0,
  `fill_numbers` 는 글을 바꾸지 않는다. 첫 판은 canonical `/kr/weekly/<KEY>.html` 만.
- **칸 풀이기** `kr/weekly_facts.py`: `ka:` 집계(`indices.<KOSPI|KOSDAQ>.pct|end`·`flows.<시장>.<주체>`·
  `flows_sessions_by_market.<시장>`·`sessions`·`industry.<업종>.pct|sessions|rank`), `ks:` 세션 원장(`flows.<시장>.<주체>@D` —
  `_sessions[D].flows` → 그 주 가장 늦은 세션의 `extra_flows[D]` → D 가 끝 날이면 `kr_flows.json` 그 날 행(시장 `latest_date == D`
  이고 `flows_provisional`, 표지 「당일 잠정」); `industry.<업종>@D`), `kl:` 지수 원장(`<지수>.close|pct@D`), `dv:streak`(수급
  `buy|sell`·지수 `up|down`, 달력 = 지수 원장 날짜, 값 모르는 날·원장 첫 행에 닿으면 칸 없음). **칸 무효**: 집계 key·complete·
  end_date, `ka:indices.*.pct` ≠ 원장 재계산(4자리, `kr.period._pct`), 업종 세션값 하나라도 |x|>30. 모든 칸의 관측일 = end_date.
  연속 칸에는 「당일 잠정」을 달지 않는다(수급 값 칸 `ks:flows…@끝 날`에만).
- **구역** `config/number_fill.json` `markets["kr-weekly"]`: 한 주의 서사·성과·복기·다음 주에 볼 것 warn(목록 밖도 warn),
  `data-research-summary` 블록은 규칙에서 뺀다.
- **막는 꼴**(`kr/weekly_rules.py`, 켠 판 — A 는 기존 칸 대조): **K** 칸 없는 수급 연속 거래일. 문장에 주체(외국인·기관·개인)와
  매매 낱말이 있고 숫자 자리가 K1-K5(계획 파일 「K 꼴 전부」 그대로)면 그 숫자에 `dv:streak(ks:flows.…)` 칸. 숫자 뒤 「만에·동안·
  합계·만·만으로·가운데·모두·사이·합산」, 지수 주어 절(절에 주체가 없고 「코스피는·지수가」 또는 「하락을 멈·이어·끝」), 「다음 주에
  볼 것」 구역은 뺀다. h1·`<title>`·meta 설명(description·og:description)의 K 꼴은 본문에 같은 값으로 풀리는 `dv:streak(ks:flows.…)`
  칸이 있어야 한다(시장·주체·방향까지 짝짓지는 않는다 — 일어난 적 없음, codex 설계 1회 범위 밖 제안 받지 않음). US C·E 는 쓰지 않는다.
- **알림**(막지 않는다, 끈 판에도 나온다): 세션 업종 이상값, 거래대금 상위·업종 자료가 있는 날 < 세션 수, 「받았·받아·받고·받으며」
  + 판 주체 — 날짜 없는 문장은 기간 표지(「표의·한 주·이번 주·주간·N거래일 동안·합계·만으로」)가 있을 때 주간 확정치 합으로, 주 안
  날짜 하나뿐인 문장은 그날 세션 값으로 받은 몫 < 50%, 집합 주장(주체·WICS 섹터·「금융」·그 주 업종 + 「만·뿐」(「만이 아니라」 제외)·
  「혼자·홀로」(「혼자가 아니」 제외)·「유일하게」 — 참거짓은 가리지 않는다), 한글 수사 수급 연속(「나흘 연속」), 지수 연속 거래일.
- **집계 검산 — 스위치·칸과 무관하게 지금부터**: `check_period.py --market kr` 가 집계 `indices.<지수>.pct` 를 같은 폴더(`--agg` 의
  `kr/data`) `history/kr_market.jsonl` 로 다시 재서 4자리가 다르면 위반 「집계 주간 등락이 원장과 다르다 … python3
  scripts/kr/period.py --refinalize <KEY>」. 원장을 못 읽으면 위반(검산 없이 통과시키지 않는다). `--refinalize` = 그 주 `_sessions`
  + 지금 원장으로 `finalize` 만 다시(수집 없음), `_` 열쇠(`_sessions`·`_provenance`)와 끝 줄바꿈 유무는 그대로, 판 관리가 보류한
  주(`missing` 의 「held:」)는 거절.
- **check_period 칸**: KR 은 `--market kr` 이고 글에 `data-ref` 가 있을 때만 `weekly_slots(…, market='kr')` 가 같은 풀이기로 칸을
  풀어 풀이기 값을 허용 집합에 더한다. 칸 0개 글은 판정이 칸 이전과 같다 — 단 집계 검산은 예외.
- **배선**: WEEKLY_ORCHESTRATOR STEP 5 — writer 산출 → `kr_weekly_<KEY>.first.html` → fill → check_number_sources(꺼진 동안 막지
  않음) → check_period. 집계 검산 위반이면 writer 가 아니라 `--refinalize` 하고 다시 만든 집계를 발행 커밋에 넣는다.

**실측(발행 커밋의 글·집계·원장·kr_flows.json, W37·W39-W48 11편)**: K 꼴 **33**(본문 17 + h1 4 + 제목 2 + description 5 +
og:description 5), HEAD 33. 설계 실측 「34 = 본문 21 + 머리 13」은 측정 스크립트가 지수 주어 W42 「7거래일 연속 하락을 멈췄고」와
「다음 주에 볼 것」 W47 「7거래일째로 이어지는지」(둘 다 설계가 빼는 것)를 넣고 W46 「앞선 7거래일 순매도」를 같은 문장의 「7거래일」로
접은 수다(34 − 2 + 1 = 33; 본문+h1 = 21 은 같다). 33개 모두 그 주 자료로 풀리는 칸 하나에 묶인다(시험의 전수표) — 칸 값이 쓴 수와
다른 것은 W44 발행본 넷(h1·본문 「2거래일」 = 설계의 「본문 2」, description·og:description = 설계의 「설명 1」, 같은 글이 두 자리),
HEAD 0. 끝 날 연속(W45 11/6·W47 11/20)은 발행 커밋 kr_flows.json 당일 잠정 행으로 센다. 집계 검산: 발행 커밋 11편 중 W42 두 지수만
(-11.2181 vs -14.4565, -6.4073 vs -10.9261), HEAD 0. `--refinalize` 는 W42 발행 커밋 `_sessions` + HEAD 원장으로 HEAD 집계를
바이트까지 다시 만들고, HEAD 11편은 다시 만들어도 바이트가 같다. 알림(발행 커밋): 받은 몫 1(W47 46%), 집합 주장 9(W44 「금융만」·
W39 「반도체(+2.79%)뿐」 포함, HEAD 8), 이상값 1(W39 가정용품), 자료 날 수 1(W37 거래대금 3/5), 지수 연속 1(W42), 한글 수사 1(W41
「나흘 연속」). check_period(오늘 레포 회수 파일) 판정은 7b6bf7e9 판과 줄까지 같고, 더해진 줄은 W42 발행 커밋의 검산 둘뿐.

**켜기 전 할 일**: 작성자 지시문(`period-report-writer` KR 절)에 칸 쓰는 법, STEP 5 「막지 않는다」 풀기. 알던 한계 둘 — ① 수집기는
`extra_flows` 를 같은 주 안에서만 채워 금요일 확정 수급은 그 주 `_sessions` 에 들어가지 않는다(끝 날 칸은 발행 때의 kr_flows.json
당일 잠정 행으로만 풀린다), ② 그래서 kr_flows.json 이 다음 날로 넘어간 뒤의 발행 뒤 재검사(HEAD)에서는 끝 날 수급·연속 칸을 다시
풀 수 없다(칸 없음 — 지어내지 않는다). 칸 단 글이 없는 동안은 아무것도 바뀌지 않는다. ③ 끝 날 `ks:flows…@D` 값 칸은
「당일 잠정」 표지를 지녀 채우기가 표지를 찍고 숫자 출처 검사가 표지를 본다(KR 일간과 같은 계약) — 이 fill → check 경로는 KR 주간
시험이 아직 없다(켜는 커밋에서 하나 둔다). ④ K1-K5 밖 연속 주장 — W47 「최근 10거래일 내내 코스닥을 팔았다」(「내내」)는 K 가 아니다
(틀린 적 없음 — 일어나면 꼴을 더한다). 발행 뒤 재검사 경로(`review/style_pass.
_period_gates`, `STYLE_REWRITE` 꺼짐)의 근거 목록(`review.kinds.evidence`)에는 지수 원장이 없다 — 그 경로를 다시 켜면 집계 검산이
「원장을 읽지 못해」로 멈추므로 `kr/data/history/kr_market.jsonl` 을 근거에 더한다.
