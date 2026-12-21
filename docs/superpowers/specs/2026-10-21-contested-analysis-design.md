# 쟁점 분석 — 충돌 주장 비교·본질·걱정 3단계 (2026-10-21)

## 미국·한국 쟁점 분석 변경 (2026-12-21)

출처가 충분한 사건을 고른 뒤 출처가 다른 공개 제목을 최대 여섯 쌍까지 비공개 실행기에서 JEV에 한 번에 보낸다. 제목 외의 기사 정보와 본문은 보내지 않는다. 대립으로 판정한 확률이 0.8 이상인 쌍의 기사 ID를 Astra 추출에만 전달한다. 응답을 받지 못해도 전체 본문 분석을 진행한다. 검증은 별도의 Astra 세션에서 인용 대조를 거친 주장과 원문을 비교한다. 공개 진단에는 JEV 처리 상태와 건수만 기록한다. 아래 과거 설계의 모델 배정은 이 절을 따른다.

## 요청

사용자(2026-10-21): 「기존의 뉴스 정리 방식은 그대로 진행하되, 세간의 주목을 받고 있는 내용이라던가 서로 상충되는 부분이 많은 주제만 저 방식대로 추가로 정리해서 레포트에 반영해 … 발행 보고서와 클라우드 루틴에 추가」, 이어 「KR과 주간 보고서도 추가해」.

방식: 한 주제의 기사들을 비교해 **충돌하는 주장만** 남긴 비교표(출처·근거 1줄) → 주장별 발언 주체(정치·군·시장·전문가)·실물 데이터 유무·신빙성 → 본질 ① 한 문장 ② 변수 ≤3 ③ 작동 방식 ④ 기억 포인트 3줄(주장 나열·기사 요약·「A일 수도 B일 수도」·방향 없는 설명·예측 금지) → 가장 걱정할 것 / 걱정하되 공포는 불필요한 것 / 사실상 가능성 낮은 것.

## 실측 (로컬, 2026-10-21 01:30 KST)

- 기존 US 피드 풀: 859행 → 중복 제거 454, 48시간 내 비-MLCC 157. **같은 사건을 매체 3곳 이상이 다룬 묶음 0개.** 커밋되는 `data/news/<date>.json`(26건, 갈래당 3)은 사건당 기사 하나라 비교가 안 된다 → 주제별 추가 발견이 필요.
- GDELT DOC 2.0: 실제 매체 URL, 본문 추출 가능(가디언·CNBC·ET·코리아타임스 등). **몇 번 연속 호출 뒤 429 가 수 분 지속.** 관련성 잡음 있음(다른 나라 재정 기사가 섞임).
- Bing 뉴스 RSS: 약관이 비상업 개인 RSS 렌더링 외 사용 금지 → 탈락. Google News RSS: 링크가 news.google.com 안에 머물러 본문 없음 → 기존 탈락 유지.
- KR 네이버 증권 주요뉴스 풀(180): 14·10·5·5·4·4개 매체 묶음 — 비교 재료는 충분. 그러나 news.naver.com·n.news.naver.com·m.stock.naver.com robots.txt 가 `Disallow: /` 와 「AI 학습·RAG 목적 봇 접근 엄격 금지」. 사용자 결정: **네이버 검색 API**(공식, 키는 레포 Secrets `NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET`, 2026-10-21 등록 확인).

## 구조 (1단계 = US 일간, 로컬 러너)

사용자 「최대한 claude 주간한도를 사용하도록」 → 「클라우드 루틴 안에서 해보고 안되면 맥 로컬 러너로」. 루틴 환경 점검(10/21): GitHub API 말고 전부 000 — GDELT·언론 18곳·네이버 API. 본문을 루틴에 넘기려면 봉인·전송 경로가 필요해 사용자 결정 「로컬로 하자」. Actions·API(WIF) 경로는 없다.

| 자리 | 하는 일 |
|---|---|
| launchd `com.fdo2a.contested-runner`(15분) → `scripts/runner_launch.py contested run` | origin/main 사본으로 러너를 돈다(검토 러너와 같은 틀) |
| `scripts/contested_local.py` | 임시 clone → 할 일 판정(`plan`) → 수집·분석 → 결과 저장 → 발행본 자리표시 채우기·게이트 → 푸시 |
| `scripts/collect_contested.py` | 피드 재수집(기존 news 파일 불변) → 사건 묶음 → **순위 먼저**(가벼운 모델, 제목만) → 1순위부터 GDELT·허용 매체 본문 ≤6 → 출처 묶음. 본문은 임시 폴더에만 |
| `scripts/contested_build.py` | Codex 구독 Astra(독립 호출, 도구·설정 끔) 추출·검증 → 원문 대조 → 가지치기 → 조립 → 문체 검사 |
| `scripts/common/contested.py` | 스키마 검증·신빙성 루브릭·시장 레지스트리·정규 렌더·게이트(순수) |
| `scripts/contested_ready.py` | 루틴 STEP 3.5-0-1: origin/main 결과를 워크스페이스로(기다리지 않는다) |
| `scripts/render_contested.py` | 자리(표식·자리표시·섹션) 하나를 ok→섹션 / 확정 none→삭제 / 미도착·재시도→자리표시 / `--omit` |
| `scripts/check_contested.py` | 최종 문서 게이트 |

**발행 순서.** 루틴은 기다리지 않는다. 결과가 이미 있으면 뉴스·산업 브리프에 섹션을 싣고, 없으면 자리표시(`<!--contested-pending-->`)로 발행한다. 러너가 나중에 결과를 만들면 발행본의 자리표시를 채우고 게이트(가독성·색·쟁점·가독성 검사·문체)를 다시 돌려 함께 푸시한다. 게이트를 못 넘으면 생략 기록. 확정된 non-ok 면 자리표시를 지운다. 발행본에 섹션이나 생략 기록이 있으면 그 날짜 결과는 다시 쓰지 않는다(발행 증거 고정). 푸시 직전 발행본이 바뀌었으면 버린다.

결과 파일 `data/contested/us/<date>.json` — `status` ok·none·error. 동결: ok, none 중 `no_candidate`·`insufficient_sources`·`no_conflict`(모델이 충돌을 내지 않음). 재시도(날짜당 5회, 10/21 사용자 지시로 3→5): 수집·본문 실패, `grounding_failed`, `verify_rejected`, `analysis_unverified`, `schema_invalid`, `style_failed`, 모델 실패. 발견 검색이 막힌 시도(`diagnostics.discovery == throttled`, US GDELT 429)는 재시도 결과일 때 횟수에서 돌려주고(`attempt_refunded`) 60분 쉰 뒤 다시 본다 — 10/21 US 10/20 이 GDELT 429 로 5회 중 4회를 태운 뒤 사용자 지시 「고쳐」. 이때 마감은 stale(기준일 + 60시간)이 맡는다. **2026-11-19 좁힘**: 돌려주는 것은 사유가 `gdelt_throttled`·`search_throttled`(추출 모델 전에 끝남)일 때뿐이고, 추출이 돈 시도는 막힌 검색 아래여도 센다(11/17 이 추출·검증을 끝까지 돌고도 돌려받아 22번 돌았다) — 그래도 60분 쉰다. 돌려준 시도까지 세는 날짜·시장당 `MAX_RUNS`(8)를 결과의 `diagnostics.runs` 에도 실어 캐시를 잃어도 상한이 걸린다. 기준일이 3일보다 오래되면 손대지 않는다.

**Mac 이 꺼져 있으면** 그날 섹션은 자리표시로 남다가, 3일 안에 켜지면 채워진다.

## 계약

- **근거 대조(F01·N01).** 주장·근거·기사 관측치마다 원문 구간(span)이 그 기사 본문에 글자 그대로 있어야 한다 — 코드가 본문을 버리기 전에 대조하고 span 은 커밋하지 않는다. 시장 관측치는 모델이 레지스트리 열쇠만 고르고 값·단위·기준일은 코드가 `market_data.json` 에서 채운다.
- **검증 호출(F01·F04).** 추출과 다른 호출이 쌍(양쪽 지지·양립 불가)·근거·관측치·분석 항목(근거 지지·조건부·권유 없음)을 판정한다. 실패 쌍 → 고아 주장·관측치 제거 → 분석이 지워진 근거를 참조하면 분석 전체 폐기(`analysis_unverified`, 재시도 가능). 재생성 루프 없음.
- **ok 조건(N02).** 생존 쌍 ≥1(쟁점·출처쌍·명제 기준 중복 제거), 최종 기사 독립 출처 ≥3, 분석 검증 통과, 스키마·문체 통과. 트리거 기록: attention(허용 매체 ≥5곳) / conflict(쟁점 ≥2개).
- **신빙성(F02·N03).** 높음 = 이 리포트의 시장 데이터로 검증 호출이 지지 판정. 중간 = 기사가 이름 붙은 통계·문서·관측을 전함(원자료 미확인). 낮음 = 일화·전언·근거 없음, 또는 익명 의혹. 같은 발표를 여러 매체가 전한 것은 교차 확인이 아니다. 루브릭은 캡션에 인쇄.
- **「사실상 가능성 낮음」.** 확률이 아니라 「필요 조건 + 지금 반대를 가리키는 관측치(counter_obs)」. 반대 관측치가 없으면 그 칸에 두지 않는다.
- **정규 렌더(F06·N07·N08).** 섹션 전체를 JSON 에서 찍고 모든 문자열을 이스케이프한다. 게이트는 같은 JSON 의 정규형(및 가독성·색 변형을 입힌 형)과 문자열 동일성을 요구한다. `template`·`hidden`·`display:none` 조상, 중복 속성, 잔여 표식, 복수 섹션을 막는다.
- **상한(N14).** 미국 순위 1(제목만) + 추출 1 + 검증 1을 Astra로 호출, 본문 ≤6×20,000자, GDELT 최대 2회(20초 간격, 429 한 번 식힘), 수집 마감 900초(알람), 호출당 900초. 토큰은 `diagnostics.tokens`. 모델은 환경 변수 `CONTESTED_MODEL`·`CONTESTED_PICK_MODEL`. 전부 Mac 에 로그인된 구독 한도를 쓴다(5시간·주간 한도는 루틴과 공용).
- **공개 데이터(F15).** 본문·span·로그 본문 금지. 공개 필드는 메타데이터·한국어 의역·판정·코드형 사유뿐. 디버그 덤프(`CONTESTED_DEBUG`)는 레포 밖 로컬 폴더에만.

## 게이트가 증명하지 못하는 것

정규형 동일성은 「발행본이 검증된 데이터와 같다」까지다. 추출·검증 호출의 의미 판단(주장이 원문 뜻과 같은가, 두 주장이 정말 양립 불가인가, 인과 해석이 타당한가)은 모델 판정이며 증명이 아니다. span 대조는 원문에 그 구간이 있다는 것만 보이고, 의역이 충실하다는 것은 보이지 않는다.

## 2단계 — KR 마감 브리프 (2026-10-21)

**출처.** 발견 = NAVER API HUB 뉴스 검색(`naverapihub.apigw.ntruss.com/search/v1/news`, 헤더 `X-NCP-APIGW-API-KEY-ID`·`X-NCP-APIGW-API-KEY`, 키는 Mac 키체인 `fdo2a-naver-client-id`·`-secret`, 일 25,000). 옛 개발자센터 엔드포인트는 2026-07-31 신규 신청이 막혀 401 이다. 키 정지·한도 초과에 대비해 언론사 RSS 18곳(실측)을 대체 경로로 둔다(아래 「자동 대체」).

**자동 대체.** `NaverSource` 1순위, `RssSource`(언론사 자체 RSS 18곳) 대체 — 같은 `discover`·`expand` 경계. 사전 점검·수집 중 `naver_auth`(401·403)·`naver_throttled`(429·한도)·`naver_keys_missing` 이면 그날(KST) RSS 로 바꾸고 사유를 `diagnostics.source_switch` 에, 그날 다음 tick 은 네이버를 부르지 않는다(Mac 로컬 상태 파일). 네트워크·5xx 는 바꾸지 않는다(재시도). RSS 는 최근 N건만 싣는다 — 발견 창 앞쪽을 덮지 못한 피드가 있으면 `truncated`(그날 결론을 동결하지 않음). 줄이는 조치: 검색 결과(제목·요약)는 모델에 넣지 않는다 — 사건 고르기는 코드(발행사 수·논쟁 신호 가점·시황 묶음 감점), 모델은 언론사 사이트에서 받은 본문만 본다. 공개 JSON 의 제목도 언론사 면의 것. 

| 자리 | 하는 일 |
|---|---|
| `scripts/collect_contested_kr.py` | 검색 쪽넘김(기준 시각 뒤 건너뜀, 창 미도달 = `truncated`) → 한국어 낱말 묶음(공통 ≥3·자카드 ≥0.25) → 코드 순위 → 후보 확장(같은 사건 규칙으로 걸러 주목 계수) → 언론사 본문 |
| `common/contested.MARKET_CFG` | 시장별 발행본·결과 경로, 셸, 변형(KR 은 가독성만), 시장 파일 |
| `common/contested.market_registry_kr` | 지수·국고채·CD·회사채·코스피 수급(최신 행이 기준일일 때만, 잠정 표기)·원·달러(세션 파일이 그 기준일이고 시각이 있을 때만)·전일 미국 지수 |
| `contested_local.py` | 시장 교대(직전 tick 의 시장을 뒤로), 분석 tick 당 1건, KR 키는 키체인에서, KR 게이트 확장 |
| `review_gate.py`·`review/corrector.py` | 쟁점 자리만 바뀐 판은 발행 커밋이 아니다, 검토 스냅샷에서 섹션을 뺀다, 정정 재생에 `check_contested` |

**본문 계약.** 허용 목록 발행사(31곳, 호스트 접미사 → 발행사; 다양성 한도 = 발행사당 2건, 전송 호스트와 구분). robots 는 자체 UA 토큰으로 `*` 그룹을 따르고, 보수 정책으로 `Claude-User` 를 명시적으로 막은 곳도 뺀다(표준상 의무 아님 — 우리 선택). 리다이렉트는 매 이동 전에 허용 목록·robots·`naver.com` 경계를 다시 본다. 본문 = JSON-LD(기사 형) → `itemprop=articleBody` → 흔한 본문 상자 → `<p>`, 앞 단계가 있으면 뒤로 가지 않는다. 하한 300자. 통신사 = 본문 앞 400자의 `(서울=연합뉴스)`·`[서울=뉴시스]`·`(서울=뉴스1)` 꼴.

**시각.** 편집 기준 시각 = D 20:00 KST 고정(`cutoff_at`) — 다음 날 채워도 그 뒤 기사는 쓰지 않고, **그 전에는 분석하지 않는다**(18-20시 보도가 빠진 채 동결되지 않게). 그래서 18:00 KR 루틴은 늘 자리표시로 나가고 20시 뒤 tick 이 채운다. 발견 창 24시간, 확장·본문 창 72시간(RSS 는 두 창의 커버리지를 따로 본다).

**재시도.** 고른 후보에 일시 실패(`fail`·`robots_unavailable`·`time_cap`)가 남거나 발견·확장이 창을 다 못 봤으면 동결 none 대신 `fetch_incomplete`(US 도 같은 규칙). `blocked`(robots·허용 목록·403)는 영구라 세지 않는다. 검색 창을 다 못 본 날 후보가 없으면 동결하지 않는다.

**발행 뒤 채우기(KR).** `apply_readability` → `check_contested` → strict readability → style → `verify_post`(자기 대조, 레이아웃만) → 섹션 밖 본문이 바이트 그대로인가 → KR 데이터 게이트(session·weight·news·movers·fund)를 **그 글을 넣은 커밋의 kr/data** 로 앞판·뒷판에 돌려 새 실패만 막는다(원래 실패하던 게이트는 섹션 탓이 아니다). 못 넘으면 생략 기록.

**사후 검토.** 쟁점 자리만 바뀐 판(자리 정규화 뒤 앞판과 같음; 자리가 사라진 판은 그 커밋 결과가 확정 non-ok 일 때만)은 발행 커밋으로 치지 않는다 — 근거는 원래 발행 커밋의 kr/data. 판은 검토 대상으로 남고(조판으로 넘기지 않는다), 검토자에게는 섹션을 뺀 글을 준다. 정정 재생 게이트에 그 판의 JSON 으로 `check_contested`, 정정 진입 검사도 쟁점 자리만 다른 판을 받는다. 문체 패스는 쟁점 섹션 문단을 뽑지 않는다(`prose_swap`).

**남은 위험.** 순위가 코드라 「엇갈릴 만한 사건」을 모델보다 못 고를 수 있다(시황 감점·논쟁 가점으로 보정, 10/20 실측 1순위 = 원·달러 연저점). 출력 토큰 상한은 CLI 에 없다. US 는 기준 시각 고정·일시 실패 동결 금지 가운데 앞의 것을 아직 쓰지 않는다(후속).

## 다음 단계의 조건

- ~~KR 일간(2단계)~~ → 아래 「2단계 — KR 마감 브리프」(2026-10-21 구현).
- **주간(3단계).** 새 합성 호출 없이 그 주 일간 ok 파일의 **결정적 연대기 + 마지막 검증된 일간 분석**(기준일 표기). span=weekly·기간 키·일별 입력 해시 목록·전역 ID 네임스페이스, `check_period` 와의 수치 출처 연결, 주간 스냅샷 수명주기와 분리.

## 이력

설계 검토 2회(치명 1·중대 14 → 치명 1·중대 13)와 판정 표: `../plan.md` 「2026-10-21 — 쟁점 분석」.

## 2026-11-04 — 「엇갈린 시각」 기준 확대 + 분석 1회 수선 (`PROMPT_VERSION 2026-11-04.1`)

**왜.** 10/21-11/03 US 11·KR 10회 실행에 발행 0. `CONTESTED_DEBUG` 재현(US·KR 11/03)으로 두 원인을 확인했다. ① 추출은 의견·전망 차이를 충돌로 내는데 검증은 「동시에 참일 수 없는가」로 판정해 거절했다(verify_rejected 11회 — US 11/03: 「교착이 가장 유력」 vs 「완만한 부양 확률↑」, 주장·근거 판정은 모두 참, incompatible 만 거짓). ② 분석 노드 하나만 실패해도 분석 전체를 버렸다(analysis_unverified 7회 — KR 11/03 재현: 12 노드 중 2 실패). 사용자 결정 「엇갈린 시각까지」(11/04).

**기준.** 쌍마다 추출이 공통 질문 `question_ko` 를 적고, 검증은 `divergent`(그 질문에 반대 방향으로 답하는가 — 모순뿐 아니라 전망·견해의 반대 답도 참; 시점·범위·단위 차, 같은 방향·정도 차, 실제로는 다른 질문, 보완 관계는 거짓 — 최빈 시나리오와 확률 변화는 다른 질문)·`same_statistic`(같은 측정 주체의 같은 지표가 잠정·확정·전재 차로 갈렸는가 — 다른 주체의 따로 센 값은 거짓)를 판정한다. 통과식 `supported_a is True and supported_b is True and divergent is True and same_statistic is False`, 누락은 거절. `incompatible` 은 `diagnostics.verified.strict_pairs` 로만 센다 — 신호 저하를 재는 지표.

**수선.** 분석 문제가 있고 임계(주목 ≥5 또는 쌍 ≥2)를 넘으면 실패 경로만 한 번 고쳐 쓰게 하고(`REPAIR_PROMPT`, 기사 본문 없이 살아남은 주장·관측치만), 고칠 경로 밖 노드가 바뀌었거나 var_id 순서·개수가 바뀌면 거부, 병합한 분석 **전체**를 한 번 다시 검증한다(쌍·주장 판정은 1차 고정). 실패 경로가 노드의 절반을 넘으면 하지 않는다(`REPAIR_MAX_RATIO`). 임계 미달이면 수선하지 않고 `analysis_unverified`(재시도)로 남긴다 — 영구 동결하지 않는다. `CONTESTED_REPAIR=0` 이면 끈다. 진단 `diagnostics.repair`.

**남은 위험.** 전망 대 견해 쌍은 신빙성 「낮음·낮음」으로 나갈 수 있다 — strict_pairs 비율을 2주 본다. review-gate 는 쟁점 섹션을 떼고 보므로(`review_gate._drop_contested`) 사후 안전장치가 아니다 — 첫 ok 결과들은 JSON 과 섹션을 직접 읽어 확인한다.

## Kept from local notes (2026-12-06)

- **Naver search API moved to NAVER API HUB** (notice https://developers.naver.com/notice/article/32530 — new developer-centre sign-ups closed 2026-07-31, old keys end 2027-06-30; docs https://api.ncloud-docs.com/docs/naver-api-hub-search-news). Call `GET https://naverapihub.apigw.ntruss.com/search/v1/news` with headers `X-NCP-APIGW-API-KEY-ID` / `X-NCP-APIGW-API-KEY`; the old `openapi.naver.com` + `X-Naver-Client-*` answers 401 errorCode 024 「NID AUTH Result Invalid」. Key lengths 10 and 40 are normal. Check the migration notice before trusting a surviving developer-centre page.
- **Zero publishes until 2026-11-04** had two causes: extraction called differing opinions "conflicts" while verification required claims that cannot both be true, and `prune()` discarded the whole analysis when any one node failed. Fixed 2026-11-04 (`question_ko`, `divergent`·`same_statistic`, one repair pass for failed nodes then re-verify the merged analysis).
