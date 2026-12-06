# US 브리프 — 연준 이벤트 발언록 (2026-09-02)

> 이 문서는 `site/scripts/us/CLAUDE.md` 에 있던 설계 서술을 **원문 그대로** 옮긴 것이다.
> 2026-09-05 지침 축소 작업에서, 이 파이프라인만 설계 spec 이 없어 잘려 나갈 위험이 있었다.
> 활성 계약(게이트 이름·마커·인용 규율 넷)은 잎사귀에 남아 있고, 아래는 그 판단의 근거다.

## 발단

사용자 지시: 「잭슨홀 미팅이나 fomc같은 중요한 이벤트가 나오면 거기서 연준의장이 했던 발언들을
상세하게 정리하는 칸을 하나 만들어서 분석하고 정리해. 그리고 거기서 나올 투자 아이디어도 같이 만들어」

## 설계 서술 (CLAUDE.md 원문)

**연준 이벤트 발언록** (2026-09-02 사용자 지시 「잭슨홀 미팅이나 fomc같은 중요한 이벤트가 나오면 거기서 연준의장이 했던 발언들을 상세하게 정리하는 칸을 하나 만들어서 분석하고 정리해. 그리고 거기서 나올 투자 아이디어도 같이 만들어」): FOMC·잭슨홀처럼 **의장이 실제로 말한 날에만** 열리는 섹션(§10, 매크로 논리 뒤·멀티에셋 앞). 대부분의 날에는 아예 없고, 그 침묵은 프롬프트가 아니라 게이트가 강제한다 — thesis 파이프라인의 `check_silence()` 와 같은 이유로 「이벤트 있을 때만 써」는 프롬프트로 안 지켜지고 매일 쓰게 두면 논평란이 된다. **막으려는 실패는 수치 창작이 아니라 «인용 창작»이다** — 지어낸 숫자는 데이터 파일과 맞대면 걸리지만 지어낸 발언은 그럴듯할수록 안 걸리고, 따옴표를 치는 순간 하지 않은 말이 지면에 남는다. 그래서 규율을 뒤집었다: Actions 가 원문을 통째로 받아 커밋해 두고(`scripts/collect_fed_events.py` → `data/fed/<key>.txt`), 발행 게이트가 **발행본의 모든 `<blockquote>` 를 그 원문과 글자 그대로 대조**한다(정규화는 조판 따옴표·줄표까지만, 낱말을 바꾸면 걸린다). **원문을 못 받은 이벤트는 인용을 아예 금지**한다(삭제 > 창작). 인용 규율은 넷이다 — ① `<blockquote>` 안에 태그 금지(`<span hidden>not </span>` 하나로 게이트가 읽는 문장과 독자가 보는 문장이 갈린다) ② 생략은 두 번까지·조각은 저마다 25자 이상(「We do [...] expect」처럼 부정어만 생략 표시 뒤로 숨기면 뜻이 정반대가 된다) ③ 조각은 원문 순서대로 2,000자 안에(속기록에서 «한 사람의 한 발언»이 90분위 1,799자라 한 답변 안의 생략은 통과하고 서로 다른 질문의 답을 잇는 것은 막힌다) ④ 표식 밖의 `<blockquote>` 는 발행 차단(정상 인용 옆에 창작 인용을 하나 더 놓는 우회를 막는다). 넷 다 2026-09-02 codex 검토가 실제로 뚫어 보인 뒤 막은 것이다. 이벤트 판별은 연준 RSS 3종(`press_monetary`·`speeches`·`testimony`)이고 **의장 이름을 하드코딩하지 않는다** — 연설 피드 제목은 「Warsh, In Our Time」처럼 성만 있고 직함이 없어(2026-09-02 실측) 직함은 연설문 페이지 서명줄(「Chairman Kevin Warsh」)에서 읽는다. 의장은 바뀌고 「Vice Chair」를 「Chair」로 읽으면 부의장 연설이 의장 발언으로 실린다. 잭슨홀은 개최지 문구(`Jackson Hole`·`economic policy symposium`)로 가른다. **성명문은 변경점을 계산한다** — FOMC 성명은 한 낱말을 바꿔 신호를 주는 문서라 직전 성명 대비 문장 단위 redline(`redline()`)이 알맹이고, 본문을 못 자르면 **None 을 돌려주고 비교를 포기한다**(못 자른 페이지를 그대로 본문 삼으면 쿠키 안내가 「변경점」이 된다 — 실측 add 20·removed 7). **기자회견 전문은 회의 3주쯤 뒤에 열린다**(실측: 06-17 전문 200 / 08-19 404). 그날 `presconf-<날짜>` 이벤트로 따로 뜨고, 성명 당일에 이미 열린 회의는 `seen.json` 이 중복을 막는다. 아이디어는 4요소(근거 발언 → 전달 경로 → 표현 수단 → 무효화 조건)이고 **지면에 실린 인용에 걸리지 않은 아이디어는 막힌다**. 앞을 내다보는 문턱 값은 `data-invalidation` 블록 안에만 쓸 수 있다(우리가 거는 문턱이지 데이터가 준 값이 아니라서 그 블록만 창작 검사 면제 — 본문에 목표가를 적으면 걸리고 그게 의도다). **이 섹션은 등급을 움직이지 않는다** — 스탠스는 `allowed_grades`, 레짐은 `macro_eval.json` 이 정하고 여기서 할 수 있는 것은 주장뿐이다. 인용 블록은 윤문 단계가 **애초에 뽑지 않고**(`prose_swap` 의 `_balanced_div`, 에디터 노트와 같은 규율), 번역은 `fed-trans` 클래스로 문체·가독성 검사에서 빠진다(충실도로 판단할 글이지 문체로 판단할 글이 아니다). 무게중심 게이트는 이 섹션을 시황군에도 판단군에도 넣지 않는다 — 사건이면서 해석이라 어느 쪽으로 세도 비율이 왜곡되고 FOMC 날 커지는 것이 정상이다. 게이트 `scripts/check_fed.py` → `scripts/us/fed_gate.py`, 로직 `scripts/us/fed_events.py`(TDD 46 tests), writer 사양은 `.claude/agents/brief-report-writer.md` 「섹션 10. 연준 이벤트」

## 관련 파일

- 게이트 `scripts/check_fed.py` → `scripts/us/fed_gate.py`
- 로직 `scripts/us/fed_events.py`
- 원문 수집 `scripts/collect_fed_events.py` → `data/fed/<key>.txt`
- writer 사양 `.claude/agents/brief-report-writer.md` 「섹션 10. 연준 이벤트」

## Lesson kept from local notes (2026-12-06)

Review before commit found what 1,088 passing tests did not: the number-invention gate let 「하이일드 스프레드 467bp」 (10-year 4.67 ×100) through on a real post, and a second review after all first-round fixes found one more critical hole (an invented quote inside an upper-case `<BLOCKQUOTE>` vanished from the check only). A gate's builder shares its blind spots — ask the reviewer item by item whether each listed failure can get through, and do not stop after one round.
