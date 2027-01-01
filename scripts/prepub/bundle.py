"""발행 전 codex 검토 묶음 — 초안 글과 프롬프트, 그리고 근거를 꺼낼 공개 커밋.

묶음에는 **글과 프롬프트만** 담는다. 근거 데이터는 이미 main 에 커밋돼 있으므로(수집 커밋) 비공개 검토
워크플로가 `data_commit` 에서 직접 꺼낸다 — 발행 뒤 검토(`review_gate.review_one`)가 발행 커밋에서
꺼내는 것과 같은 방식이다. 그래서 작업 폴더의 근거가 그 커밋과 다르면(손댄 데이터) 묶지 않는다.
"""
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import subprocess

import review_gate as gate

POST_PATH = {'us': 'posts/{date}.html', 'kr': 'kr/posts/{date}.html', 'us-news': 'news/{date}.html',
             'kr-news': 'kr/news/{date}.html', 'jp': 'japan/daily/{date}.html'}
# 근거 폴더 — 일간은 발행 뒤 검토와 같은 표(`review_gate.SNAPSHOT`). US 뉴스·산업 브리프(2026-11-28)는 일간과 같은 data/,
# KR 뉴스(2026-11-30)는 KR 일간과 같은 kr/data/, 일본 일간(2026-12-03)은 입력 고정이 읽은 커밋의 japan/data/ 다.
# review_gate.SNAPSHOT 에는 넣지 않는다 — 발행 뒤 러너가 그 표의 열쇠를 시장으로 읽는다.
DATA_DIR = dict(gate.SNAPSHOT, **{'us-news': 'data', 'kr-news': 'kr/data', 'jp': 'japan/data'})
NEWS_SECTIONS = ('us-news', 'kr-news')
# 뉴스 글 — 작업 공간에서 작성자가 읽은 파일과 맞대는 법. 묶기 전에 data_commit 의 판과 맞댄다.
# us-news(설계 news_prepub v1.3 §2.3): 두 파일을 바이트로. kr-news(KR 설계 v1.2 §2.3): 뉴스 파일 하나를 **읽은 내용으로** —
# `routine_due.py kr-news-input` 이 P 의 판을 다시 직렬화해 쓴다(바이트는 수집기 꼴이 바뀌면 매일 다르다). 시세 파일은
# 맞대지 않는다 — 작업 공간에 없다(작성자는 레포의 것을 읽는다, KR 설계 §5-7).
NEWS_WS_FILES = {'us-news': (('news/{date}.json', 'bytes'), ('market_data.json', 'bytes')),
                 'kr-news': (('news/{date}.json', 'json'),)}
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

# 주간 3종(2026-12-03, 설계 weekly_prepub v1.4 §2.1·2.3 — 로컬 `../plans/attachments/2026-11-17-prepub-all/weekly_prepub_design_v1.md`).
# 날짜 칸은 **그 주 ISO 금요일 WD** 다(기록 `reviews/prepublish/<섹션>/<WD>.json`, 요청 ID `<섹션>-<WD>-…`). 글 경로만
# WD 의 ISO 주로 되짚는다(`post_path`).
WEEKLY_POST = {'us-weekly': 'weekly/{key}.html', 'kr-weekly': 'kr/weekly/{key}.html',
               'jp-weekly': 'japan/posts/{key}.html'}
# 주간 근거 — 작성자가 읽는 파일의 절반이 제출 때 어느 커밋에도 없다(이 런이 만든다 — 발행 커밋 516bbdd0 이 처음 넣는다).
# 그래서 일간처럼 커밋에서 꺼내지 않고 **작업 공간의 바이트를 묶음에 싣는다**(`ev01`…). 어떻게 싣나:
#   ws   — 이 런이 만들었다(작업 공간에만 있을 수 있다). 있어야 한다. HEAD 와 견주지 않는다.
#   head — HEAD 와 바이트가 같아야 한다(다르면 손댄 자료 — 묶지 않는다). 있어야 한다.
#   opt  — head 와 같되 작업 공간에 없으면 싣지 않는다(`data/history/close_check.jsonl` 은 W48 뒤에 생겼다).
#   prev — 지난주(`{pk}` = WD 7일 전의 ISO 주). HEAD 에 있을 때만 싣는다 — 없으면 프롬프트가 「지난주 자료 없음」.
#   days — 그 주 일간 글(집계의 start_date~end_date). HEAD 에 있는 날만 — recap 만 받은 검토의 오탐(7a8ffb60 기각 2건).
# KR 집계는 `ws` 다(12/03 「받아」 (가)): STEP 5 게이트가 원장과 어긋난 집계를 `kr/period.py --refinalize` 로 다시 만들고
# 그 판을 발행 커밋에 넣는다(63c7662c, WEEKLY_ORCHESTRATOR STEP 5) — HEAD 와 같아야 한다고 하면 고친 주가 늘 선다.
# KR `kr_flows.json` 은 날짜 없이 덮어쓰는 파일이라 `ws` 다 — 마지막 거래일 당일 잠정 수급이 원장에는 아직 없다
# (`kr/weekly_facts.py`). 늦은 글은 그 주 끝 커밋 판으로 갈아 놓고 돈다(`late_workspace.py pin`).
# 연구 원장(8.2 MB)·기사 본문은 싣지 않는다(설계 §2.3).
WEEKLY_EVIDENCE = {
    'us-weekly': (('recap_us.json', 'ws'), ('data/weekly_ext/{key}.insight.json', 'ws'),
                  ('data/period_scorecard.json', 'ws'), ('data/history/period_scorecard.jsonl', 'ws'),
                  ('data/weekly/{key}.json', 'head'), ('data/history/market.jsonl', 'head'),
                  ('data/history/macro.jsonl', 'head'), ('data/history/releases.jsonl', 'head'),
                  ('data/history/close_check.jsonl', 'opt'), ('data/weekly/{pk}.json', 'prev'),
                  ('posts/{day}.html', 'days'), ('data/weekly_ext/{key}.json', 'opt'),
                  ('weekly/{pk}.html', 'opt')),
    'kr-weekly': (('recap_kr.json', 'ws'), ('kr/data/weekly/{key}.json', 'ws'), ('data/period_scorecard.json', 'ws'),
                  ('kr/data/kr_flows.json', 'ws'), ('kr/data/history/kr_market.jsonl', 'head'),
                  ('data/history/macro.jsonl', 'head'), ('kr/data/weekly/{pk}.json', 'prev'),
                  ('kr/posts/{day}.html', 'days')),
    'jp-weekly': (('japan/data/{key}.json', 'ws'), ('japan/data/{key}.news.json', 'ws'),
                  ('japan/data/{pk}.json', 'prev'), ('japan/posts/{pk}.html', 'prev')),
}
WEEKLY_AGG = {'us-weekly': 'data/weekly/{key}.json', 'kr-weekly': 'kr/data/weekly/{key}.json'}
# US 진단 파일의 `next_events` 는 조립이 meta.json(작성자 출력)에서 옮겨 적은 것이다(build_weekly_insight assemble) —
# 근거가 아니다(12/03 「받아」 (나), 516bbdd0 4건). 묶음 판에서 그 칸만 뺀다. 「다음 주」 표의 그 행은 일간 글로 가른다.
WRITER_KEYS = {'data/weekly_ext/{key}.insight.json': ('next_events',)}
EVIDENCE_MAX = 24            # 러너 review.yml 이 받는 수(`ev01`-`ev24`)


def week_key(day):
    """날짜(그 주 ISO 금요일) → ISO 주 키 `2026-W48`."""
    y, w, _ = dt.date.fromisoformat(day).isocalendar()
    return f'{y}-W{w:02d}'


def post_path(section, date):
    """섹션·날짜 칸 → 글 경로. 주간은 날짜 칸(WD)의 ISO 주로 되짚는다."""
    if section in WEEKLY_POST:
        return WEEKLY_POST[section].format(key=week_key(date))
    return POST_PATH[section].format(date=date)


class BundleError(Exception):
    """묶을 수 없다 — 발행 전 검토 없이 발행으로 넘어간다(이유는 메시지)."""


def request_id(section, date):
    return f'{section}-{date}-{secrets.token_hex(6)}'


def _sha256(b):
    return hashlib.sha256(b).hexdigest()


def _git(root, *args):
    out = subprocess.run(['git', '-C', root, *args], capture_output=True, text=True)
    if out.returncode:
        raise BundleError(f'git {" ".join(args[:2])} 실패: {out.stderr.strip()[-200:]}')
    return out.stdout.strip()


NOTES_LINE = ('\n작성자가 읽은 리서치 노트: `research_notes.md` — 뉴스 원인·컨센서스·발언의 정본이다. 근거 데이터에 '
              '없는 원인·보도 설명은 여기서 찾고, 여기에도 없을 때만 「근거 없는 단정」으로 지적한다.\n')


# 발행 전에 **고치는** 문체 지적은 번역투와 용어뿐이다(2026-11-07 「번역투 고치는것만」, 2026-11-18 명료성으로 넓힘 —
# 설계 `../design-clarity-review.md`). 확신도 두 분류와 「논리·사실관계 의심」은 문체가 아니라 정확성 몫이다
# (`split.ROUTES`). 「문장 구조」「지시 대상 불명확」은 발행 전 편집 계약(STYLE_CLOSE §13 — 문장을 쪼개거나 뜻을
# 더하지 않는다)으로 풀 수 없어 **기록만** 한다. 반복·끊긴 흐름은 여전히 묻지 않는다. 발행 뒤 검토의 프롬프트는 그대로다.
PREPUB_KINDS = ('판단 세기 흐림', '원문에 없는 관계', '논리·사실관계 의심',
                '번역투', '용어', '문장 구조', '지시 대상 불명확')
RECORD_ONLY_MAX = 5   # `split.RECORD_MAX` 와 같다(시험이 본다) — 여기서 split 을 끌어오지 않는다
PREPUB_STYLE_PROMPT = """

**문체 지적(지적만 — 고친 문장을 쓰지 않는다).** 위 검토와 별도로, 이 글을 PM 이 읽는 데스크 문서로 본다.
기준은 하나다: **독자가 문장을 읽고 무엇이 발생했으며 작성자가 어떤 판단을 내렸는지 이해할 수 있는가.**
문장 표본은 `.claude/agents/STYLE_EXEMPLARS.md`(읽기만). 분류는 {kinds} 일곱뿐이고, 아래 세 묶음의 순서로 적는다.

① 내용이 의심되는 곳 — ①과 ②를 합쳐 **최대 {n}건**.
「판단 세기 흐림」은 판단·전망의 세기가 근거보다 강하거나 흐린 곳, 「원문에 없는 관계」는 근거가 말하지 않는
인과·대조를 문장이 만든 곳이다. 「논리·사실관계 의심」은 뜻을 알 수 없는 까닭이 표현이 아니라 내용인 곳이다 —
앞뒤 문장·표·근거 데이터와 방향이 어긋나 보인다(예: 「오늘의 장」에서 동일가중과 시가총액가중 지수의 차이를 푼
말이 근거 데이터의 차이 수치·지수 방향과 반대다). **표현 문제인지 내용 문제인지 헷갈리면 이 분류 하나로만 적는다.**

② 낱말만 바꾸면 풀리는 곳.
「번역투」는 한 문장 안에서 낱말·어순만 바꿔 고칠 수 있는 번역한 말의 흔적이다. 「용어」는 자료의 필드·판정
이름, 그 자리에서 지은 비유, 직역한 낱말이 설명 없이 쓰여 뜻을 알 수 없는 곳이다. 금융에서 통용되는 전문 용어는
고르지 않는다.

③ 낱말만으로는 풀리지 않는 곳 — 따로 **최대 {record}건**. 발행 전에는 고치지 않고 기록만 한다.
「문장 구조」는 한 문장에 판단·근거·조건이 얽혀 무엇이 일어났고 무엇을 판단했는지 가를 수 없는 곳,
「지시 대상 불명확」은 「이 차이」「그 흐름」처럼 가리키는 말의 대상이 글에 없는 곳이다. **대상이 무엇일지
짐작해 적지 않는다** — 「대상 불명확」이라고만 적는다.

**분류마다 하나씩 채우지 않는다** — 해당하는 곳이 없는 분류는 비우고, 한 분류에 해당하는 곳이 여럿이면 뜻이 가장
안 전해지는 것부터 여럿 적는다.
「용어」「문장 구조」「지시 대상 불명확」은 **인용 뒤 문제 설명의 맨 앞에**(인용 안이 아니다) 독자가 알 수 없는 것을
표식 하나로 적는다: `(가)` 무엇이 일어났는지 · `(나)` 작성자가 어떤 판단을 내렸는지 · `(다)` 그 말이 무엇을 가리키는지.
인용은 **글에 있는 글자 그대로**, 그 문장에만 있는 대목을 고른다. 고친 문장·대안 문장은 쓰지 않는다 —
고칠 방향 한 줄만. 문장을 지우거나 옮겨야 풀리는 반복·흐름 문제는 고르지 않는다.
답의 **맨 끝**에 `{head}` 한 줄을 쓰고, 그 아래 한 줄에 하나씩
`- [분류] 「문장 인용 40자 이내」 — 문제 / 고칠 방향` 꼴로 적는다(표식이 붙는 분류는
`- [용어] 「문장 인용」 — (가) 문제 / 고칠 방향`). 없으면 그 아래에 `없음` 한 줄.
이 부분은 사실 오류 목록과 섞지 않는다.
"""


# US 뉴스·산업 브리프(설계 news_prepub v1.3 §2.5) — 정확성만 묻는다. 이 글에는 윤문을 하지 않는다(ORCHESTRATOR STEP 3.5-3).
# 답 끝 표식은 러너가 요구한다(review-runner run_review.FINDINGS_HEAD — 없으면 not_reviewed) — 그 아래 「없음」 한 줄.
NEWS_PROMPT = """읽기 전용으로 검토만 해 줘. 파일을 고치지 말고 지적만 목록으로 돌려줘.

대상: `{post}` (한국어 미국 증시 뉴스·산업 브리프 — 발행 전 초안)
근거 데이터: 같은 디렉터리의 `data/` — 작성자가 읽은 판과 같은 커밋에서 그대로 꺼낸 것이다.
- `data/news/{date}.json` — 기사마다 영문 제목(`title`)·게시 시각(`published`)·매체(`source`)·한국어 요약(`summary_ko`).
  글의 기사 블록 `data-news="<guid>"` 는 그 guid 기사의 `summary_ko` 를 옮긴 것이다.
- `data/telegram/{date}.json` — 텔레그램 채널 글. 「증권사 견해·시장 의견」 섹션의 근거다. 이 파일이 없는 날은 그 섹션도 없다 —
  그 대조만 건너뛰고 나머지를 본다.
- `data/market_data.json` — `memory`·`ai_infra`·`mlcc`·`price_context`. 메모리/DRAM·AI 인프라·MLCC 세 섹션의 표·수치의 근거다.
기사 본문은 없다 — 요약이 원문과 맞는지는 볼 수 없으니 묻지 않는다.

정확성만 본다. 세 가지다.
1. 기사 문장의 날짜·요일·인명·사명·단위·수치가 **요약 안에서**, 그리고 **영문 제목·게시 시각·같은 날 다른 기사·텔레그램과**
   어긋나는 곳. 예: 게시 시각보다 뒤의 날짜에 일이 이미 일어났다고 쓴 곳, 영문 제목의 이름과 다른 음역, 자릿수가 어긋난
   단위, 「연말」처럼 기준일이 바뀐 곳, 깨진 글자.
2. 산업 세 섹션의 표·투자 관점과 잇는 말의 수치·날짜가 `data/market_data.json` 과 어긋나는 곳 — 다른 날의 값을 「이날」로
   쓴 곳 포함.
3. 「증권사 견해·시장 의견」 섹션에서 말의 주인이 근거와 다른 곳, 근거 없는 원인 단정.

문체·번역투·문장 구조는 보지 마. 레이아웃·HTML·CSS도 보지 마.
지적마다 «위치(섹션과 기사 블록의 guid 또는 첫 문장) / 무엇이 틀렸나 / 무엇이 맞나(근거 파일과 값)»으로.
지적이 없으면 목록 자리에 「지적 없음」이라고만 적는다.
답의 **맨 끝**에 `{head}` 한 줄을 쓰고, 그 아래 한 줄에 `없음` 이라고만 쓴다 — 이 글은 문체 지적을 묻지 않는다.
"""


def news_prompt(post_path, date, notes=False):
    """뉴스 글 — 정확성만. 리서치 노트가 있으면(같은 런) 그 자리를 알린다."""
    body = NEWS_PROMPT.format(post=post_path, date=date, head=gate.STYLE_FINDINGS_HEAD)
    if notes:
        head, tail = body.split('\n\n정확성만 본다.', 1)
        body = head + '\n' + NOTES_LINE + '\n정확성만 본다.' + tail
    return body


# KR 일간(KR 설계 v1.2 §2.4) — 발행 뒤 정정의 실제 꼴(10/16-11/29)을 정확성 검토에 더한다. 위 사실 검토의 목록에 싣는다.
KR_DAILY_EXTRA = """
**KR 일간에서 특히 볼 것(위 사실 지적 목록에 함께 적는다 — 문체 지적 아래가 아니다).** 발행 뒤에 실제로 고친 꼴이다.
- 순매수·순매도의 **주체와 방향** — 누가 사고 누가 팔았나가 `kr_flows.json`·`kr_market_data.json` 과 같은가(두 시장 모두인가 한 시장인가).
- 「만·모두·내내·꾸준히」 같은 한정어가 **근거 전체에서** 참인가(다른 지수·업종·종목·시간대에 반례가 없나 —
  `kr_session`·`kr_stock_moves`·`kr_intraday` 등).
- 작성자가 표를 **세거나 더해** 쓴 개수·합계·시각(몇 개 업종, 얼마를 받아 냈나, 저점·고점 시각).
- 비교의 **기준과 방향** — 무엇 대비 무엇이 앞섰나, 「두 지수 다」인가 한쪽인가, 「움직이지 않았다」가 근거와 맞나.
- 근거 파일이 비어 있는 것을 **관측처럼** 쓴 곳 — 예: 장중 투자자별 흐름(장중 수급은 상시 결측이다).
- 정책·정치 촉매의 **날짜·심사 단계·당사자**가 `kr/data/news/` 의 그 기사 `summary_ko` 와 같은가, 요약이 유보한 것을
  단정하지 않았나.
"""

# KR 일간 — 오늘 글이 새로 내는 판단(작업 공간 `kr_stance_next.json`). 근거 커밋(HEAD)의 `kr/data/kr_stance.json` 은 어제
# 판단이다 — 러너는 묶음에서 post·prompt·notes 만 꺼내므로 파일을 더하지 않고 프롬프트 끝에 붙인다(KR 설계 §2.2).
KR_STANCE_HEAD = ('\n\n**참고 — 오늘 글의 새 판단.** `kr/data/kr_stance.json` 은 어제 판단 — 복기 대상. '
                  '오늘 글이 새로 내는 판단은 아래(작성자가 낸 `kr_stance_next.json` 그대로 — 근거 커밋에는 아직 없다):\n')


# KR 뉴스(KR 설계 v1.2 §2.4) — `NEWS_PROMPT` 의 형제. KR 뉴스는 오류의 대부분이 작성자 문장(다시 쓴 제목·잇는 말)이었다 —
# US 뉴스(요약에서 온 오류)와 반대다. 정확성만, 답 끝 표식 + 「없음」.
KR_NEWS_PROMPT = """읽기 전용으로 검토만 해 줘. 파일을 고치지 말고 지적만 목록으로 돌려줘.

대상: `{post}` (한국어 한국 증시 뉴스 글 — 발행 전 초안)
근거 데이터: 같은 디렉터리의 `kr/data/` — 작성자가 읽은 판과 같은 커밋(그날 마감브리프 발행 커밋)에서 그대로 꺼낸 것이다.
- `kr/data/news/{date}.json` — 기사마다 제목(`title`)·게시 시각(`published`)·매체(`source`)·한국어 요약(`summary_ko`).
  글의 기사 블록 `data-news="<guid>"` 는 그 guid 기사다 — 블록의 제목(`news-head`)은 작성자가 다시 쓴 것이고, 요약 문단은
  그 기사의 `summary_ko` 를 옮긴 것이다.
- `kr/data/telegram/{date}.json` — 텔레그램 채널 글. 「증권사 견해·시장 의견」 섹션의 근거다. 이 파일이 없는 날은 그 섹션도
  없다 — 그 대조만 건너뛰고 나머지를 본다.
- `kr/data/kr_market_data.json` — 그날 지수·수급·환율. 시세를 잇는 문장의 수치의 근거다.
기사 본문은 없다 — 요약이 원문과 맞는지는 볼 수 없으니 묻지 않는다.

정확성만 본다. 네 가지다.
1. 작성자가 다시 쓴 **제목·연결 문장·머리 산문·헤드라인 카드**가 그 기사의 요약·원 제목과 어긋나는 곳 — 말의 주인(누가
   말했나, 여야 공동인가 한 의원인가), 인과의 앞뒤(무엇이 먼저고 무엇이 그 여파인가), 수치가 가리키는 대상, 요약에 없는 사실.
2. 요약 문단 안의 모순 — 이름·약어·날짜·단위가 요약 안에서, 또는 제목·게시 시각·같은 날 다른 기사와 어긋나는 곳.
3. 「증권사 견해·시장 의견」 섹션에서 말의 주인과 날짜 귀속이 근거와 다른 곳(예: 지난해 글을 그날 일처럼), 근거 없는 원인 단정.
4. 시세를 잇는 문장의 수치·방향이 `kr/data/kr_market_data.json` 과 어긋나는 곳.

문체·번역투·문장 구조는 보지 마. 레이아웃·HTML·CSS도 보지 마.
지적마다 «위치(섹션과 기사 블록의 guid 또는 첫 문장) / 무엇이 틀렸나 / 무엇이 맞나(근거 파일과 값)»으로.
지적이 없으면 목록 자리에 「지적 없음」이라고만 적는다.
답의 **맨 끝**에 `{head}` 한 줄을 쓰고, 그 아래 한 줄에 `없음` 이라고만 쓴다 — 이 글은 문체 지적을 묻지 않는다.
"""


def kr_news_prompt(post_path, date, notes=False):
    """KR 뉴스 — 정확성만. 리서치 노트가 있으면 그 자리를 알린다."""
    body = KR_NEWS_PROMPT.format(post=post_path, date=date, head=gate.STYLE_FINDINGS_HEAD)
    if notes:
        head, tail = body.split('\n\n정확성만 본다.', 1)
        body = head + '\n' + NOTES_LINE + '\n정확성만 본다.' + tail
    return body


# 일본 일간 마감브리프(일본 설계 v1.5 §2.4) — 일본용 하나. `review_gate.SNAPSHOT` 에 `jp` 가 없어 공용 `prompt()` 를 못 쓴다.
# 「보는 것」 ①-⑧ 은 발행 뒤 정정의 실제 꼴(10/27-11/19)이다. 코드가 쓴 문장·표·`data-ref` 값은 게이트가 대조를 끝냈다.
# 근거 안내는 근거 커밋에 실제로 있는 경로만 싣는다(§2.3, `_jp_evidence`). 공용 `NOTES_LINE`(노트 = 원인의 정본)은 쓰지
# 않는다 — 일본의 노트는 마지막 발행본이다. 문체 부분은 KR 과 같이 붙인다(러너가 답 끝 표식을 요구한다).
JP_DAILY_PROMPT = """읽기 전용으로 검토만 해 줘. 파일을 고치지 말고 지적만 목록으로 돌려줘.

대상: `{post}` (한국어 일본 증시 일간 마감브리프 — 발행 전 초안)
근거 데이터: 같은 디렉터리의 `japan/data/` — 작성자가 읽은 판과 같은 커밋(입력 고정이 읽은 커밋)에서 그대로 꺼낸 것이다.
이 글은 아직 발행 전이라 이 날의 발행 스냅샷(`japan/data/daily/{date}.json`)은 없다 — 아래 파일이 근거다.
- `japan/data/daily/candidate/{date}.json` — 그날 수집 후보: 지수·종목·`facts`·`jgb`·`fx`·`macro`·`contrib`.
- `japan/data/news/daily/{date}.json` — 기사마다 일본어 원제목(`title`)·게시 시각(`published`)·매체(`source`)·한국어 요약
  (`summary_ko`). 글의 기사 블록 `data-news="<guid>"` 는 그 guid 기사다 — 블록의 한국어 제목과 잇는 말은 작성자가 쓴 것이고,
  요약 문단은 그 기사의 `summary_ko` 를 옮긴 것이다.
{evidence}- 글에 일본은행 절이 있으면 인용의 근거는 `japan/data/boj/` 의 그 결정 원문 `<key>.txt` 다. 실리지 않은 일본은행 이벤트는
  지적 대상이 아니다.
기사 본문은 없다 — 요약이 원문과 맞는지는 볼 수 없으니 묻지 않는다.

**코드가 쓴 것은 다시 계산하지 마.** `<p data-gen>` 문장, 표, `data-ref` 가 붙은 값은 발행 게이트가 근거와 바이트·값으로
대조를 끝냈다. 묻는 것은 **작성자가 쓴 문장이 그것과, 그리고 근거와 어긋나는가**다.
「전날…」 문장과 당일 대비 변화는 이 순서로 가른다. **당일 대비 변화는 `japan/data/daily/candidate/{date}.json` 의 변화
칸(JGB `chg_bp` 등)이 정본이다.** 직전 세션 파일은 출처(`source`)·관측일이 맞는 과거 값을 말하는 문장에만 쓴다 — 직전 발행
스냅샷의 JGB 는 출처·관측일이 당일 후보와 다를 수 있다(예: 직전 스냅샷은 재무성 값, 당일 변화는 네이버 마감 대비).{notes}

아래 여덟 가지를 본다. 발행 뒤에 실제로 고친 꼴이다.
1. 제목·리드·전략 코멘트가 같은 글의 다른 절·코드가 쓴 문장·기사 요약과 모순되는 곳.
2. 기사를 끌어 쓴 문장의 시점 — 게시 시각과 「장 마감 무렵」「오후」 같은 말이 맞나, 그 문장이 종가 방향과 맞나.
3. 나라·기관·인물(누가 했나)이 근거와 다른 곳.
4. 「전 만기·모두·만·더」 같은 한정어·비교가 근거 전체에서 참인가, 「전날…」 문장이 위 순서로 갈라 맞나.
5. 요약 문단의 날짜·인명·사명이 **일본어 원제목·게시 시각·같은 날 다른 기사**와 어긋나는 곳(음역 포함).
6. 기사 블록의 한국어 제목·잇는 말이 요약에 없는 사실을 말하는 곳.
7. 「증권사 견해·시장 의견」 절의 화자 — `relay_firm` 이 없는 이름을 증권사처럼 쓴 곳, 요약의 「전문가」를 증권사로 바꾼 곳.
8. 코드 고정 문구·표가 작성자 문장과 맞서는 곳 — 어느 쪽이 근거와 맞는지 함께 적는다.

레이아웃·HTML·CSS는 보지 마. 별도 스크립트가 검사한다.
지적마다 «위치(절과 첫 문장, 기사 블록이면 guid) / 무엇이 틀렸나 / 무엇이 맞나(근거 파일과 값)»으로.
지적이 없으면 목록 자리에 「지적 없음」이라고만 적는다.
"""
JP_NOTES = ' 마지막 발행본(`research_notes.md`)은 앞서 지면에 쓴 매크로 판단과 시장 흐름을 확인하는 데 쓴다.'
JP_NOTES_LINE = ('\n`research_notes.md` 는 작성자가 읽은 마지막 발행본이다. 직전 거래일과 날짜가 다를 수 있다. '
                 '매크로 절이 앞선 판단을 정확히 이어받았는지 확인하고, 오늘 발표와 수치는 위 근거 데이터에서 대조한다.\n')
# 직전 세션 파일 — 근거 커밋에 있는 것 하나만 가리킨다(§2.3). 직전 세션이 발행되지 않은 날(11/24 ← 11/20)은 후보뿐이다.
JP_PREV = {
    'published': '- `japan/data/daily/{p}.json` — 직전 세션({p}) 발행 스냅샷.\n',
    'candidate': ('- 직전 세션({p})은 발행되지 않았다 — 같은 커밋의 수집 후보 `japan/data/daily/candidate/{p}.json` 이 직전 세션 '
                  '값의 근거다.\n'),
    'none': '- 직전 세션 파일 없음 — 「전날…」 문장은 `japan/data/daily/candidate/{date}.json` 안의 전일 대비 값으로만 가른다.\n',
}


def _jp_evidence(root, commit, date):
    """일본 일간 — 근거 커밋에 실제로 있는 경로만 고른 근거 안내 줄(설계 v1.5 §2.3). 탐침은 일반 파일 넷뿐이다:
    `daily/<P>.json`·`daily/candidate/<P>.json`·`telegram/<S>.json`·`news/daily/stocks/<S>.json`. `boj/` 는 폴더라
    탐침하지 않는다(`_blob` 이 `BundleError` — 588221a9 에서 재현) — 프롬프트의 고정 문구 하나다.
    직전 세션 `P` 는 그 커밋의 당일 후보 `prev_session`. 후보가 없거나 `P` 를 못 읽으면 묶지 않는다(입력 고정의 필수다)."""
    raw = _blob(root, commit, f'japan/data/daily/candidate/{date}.json')
    if raw is None:
        raise BundleError(f'근거 커밋 {commit[:8]} 에 당일 후보 japan/data/daily/candidate/{date}.json 이 없다')
    prev = _parsed(raw, f'근거 커밋 {commit[:8]} 의 당일 후보').get('prev_session')
    if not isinstance(prev, str) or not DATE.match(prev):
        raise BundleError(f'당일 후보의 prev_session 을 읽지 못했다({prev!r})')
    if _blob(root, commit, f'japan/data/daily/{prev}.json') is not None:
        kind = 'published'
    elif _blob(root, commit, f'japan/data/daily/candidate/{prev}.json') is not None:
        kind = 'candidate'
    else:
        kind = 'none'
    lines = JP_PREV[kind].format(p=prev, date=date)
    if _blob(root, commit, f'japan/data/telegram/{date}.json') is not None:
        lines += ('- `japan/data/telegram/{d}.json` — 텔레그램 채널 글(`relay_firm`·`summary_ko`). 「증권사 견해·시장 의견」 '
                  '절의 근거다.\n').format(d=date)
    if _blob(root, commit, f'japan/data/news/daily/stocks/{date}.json') is not None:
        lines += '- `japan/data/news/daily/stocks/{d}.json` — 움직인 종목의 근거 기사.\n'.format(d=date)
    return lines


def jp_daily_prompt(root, commit, post_path, date, notes=False):
    """일본 일간 — 일본 프롬프트 + 문체 지적(KR 과 같다). 마지막 발행본이 있을 때만 그 파일을 말한다."""
    body = JP_DAILY_PROMPT.format(post=post_path, date=date, evidence=_jp_evidence(root, commit, date),
                                  notes=JP_NOTES if notes else '')
    if notes:
        body += JP_NOTES_LINE
    return body + PREPUB_STYLE_PROMPT.format(
        n=gate.STYLE_FINDINGS_MAX, record=RECORD_ONLY_MAX, kinds='·'.join(f'「{k}」' for k in PREPUB_KINDS),
        head=gate.STYLE_FINDINGS_HEAD)


def prompt(section, post_path, notes=False, stance_next=None):
    """발행 뒤 검토와 같은 사실 검토 + 발행 전 문체 지적(확신도·번역투·명료성). 리서치 노트가 있으면 그 자리를 알린다.
    KR 일간은 사실 검토 뒤에 KR 덧붙임(`KR_DAILY_EXTRA`)을, 맨 끝에 새 판단 JSON(`stance_next` 글자)을 붙인다."""
    body = gate.PROMPT.format(post=post_path, market=gate.MARKET_NAME.get(section, section),
                              datadir=gate.SNAPSHOT[section])
    if notes:
        body += NOTES_LINE
    if section == 'kr':
        body += KR_DAILY_EXTRA
    body += PREPUB_STYLE_PROMPT.format(
        n=gate.STYLE_FINDINGS_MAX, record=RECORD_ONLY_MAX, kinds='·'.join(f'「{k}」' for k in PREPUB_KINDS),
        head=gate.STYLE_FINDINGS_HEAD)
    if stance_next is not None:
        body += KR_STANCE_HEAD + '```json\n' + stance_next.strip() + '\n```\n'
    return body


def _blob(root, commit, path):
    """`commit` 의 `path` 바이트 그대로 — 없으면 None. `_git` 은 글자로 읽고 다듬어서 쓰지 않는다."""
    if subprocess.run(['git', '-C', root, 'cat-file', '-e', f'{commit}:{path}'], capture_output=True).returncode:
        return None
    out = subprocess.run(['git', '-C', root, 'cat-file', 'blob', f'{commit}:{path}'], capture_output=True)
    if out.returncode:
        raise BundleError(f'git cat-file 실패: {path}')
    return out.stdout


def _parsed(raw, where):
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise BundleError(f'{where} 를 JSON 으로 읽지 못했다 — {str(exc)[:80]}') from exc


def _same_as_commit(root, commit, data_dir, workspace, date, section):
    """뉴스 글 — 작업 공간의 파일이 근거 커밋의 판과 같은가(us-news 설계 v1.3 §2.3, KR 설계 v1.2 §2.3).

    다르면 검토기가 작성자가 읽은 것과 다른 자료와 맞댄다 — 조용히 넘기지 않고 묶지 않는다. 일어난 적은 없다.
    두 쪽 다 없으면 같다(그날 뉴스 수집분이 없다), 한쪽만 없으면 다르다. 맞대는 법(바이트·읽은 내용)은 `NEWS_WS_FILES`.
    """
    for rel, how in NEWS_WS_FILES[section]:
        rel = rel.format(date=date)
        ws = os.path.join(workspace, rel)
        mine = open(ws, 'rb').read() if os.path.isfile(ws) else None
        theirs = _blob(root, commit, f'{data_dir}/{rel}')
        if how == 'json' and mine is not None and theirs is not None:
            same = _parsed(mine, f'작업 공간 {rel}') == _parsed(theirs, f'근거 커밋 {commit[:8]} 의 {rel}')
        else:
            same = mine == theirs
        if not same:
            raise BundleError(f'작업 공간 {rel} 이 근거 커밋 {commit[:8]} 의 판과 다르다 — 검토기가 다른 자료와 맞댄다')


def build(root, section, date, html_path, out_dir, rid=None, notes_path=None, data_commit=None, workspace=None,
          stance_next=None):
    """→ manifest dict. `out_dir` 에 manifest.json·post.html·prompt.txt(·research_notes.md)를 쓴다.

    `notes_path` 는 작성자가 읽은 워크스페이스의 `research_notes.md` — 검토자가 같은 근거를 보게 한다(codex 구현 #2).
    `data_commit` 은 늦은 글만(2026-11-27) — 작업 공간을 꺼낸 그날 수집 커밋 C(`scripts/ci/late_workspace.py`). HEAD 는
    다음 날 자료라 검토기가 맞는 숫자를 오류로 짚는다. 작업 공간이 C 의 `data/` 를 그대로 푼 것이라 HEAD 대조는 하지 않는다.
    뉴스 글(`us-news`·`kr-news`)은 `data_commit`(브리프 발행 커밋 P, US 늦은 글은 C)과 `workspace`(작성자가 읽은 작업
    공간)가 둘 다 있어야 하고, 작업 공간의 파일을 그 커밋의 판과 맞댄다(`NEWS_WS_FILES`).
    `stance_next` 는 KR 일간만 — 작성자가 낸 `kr_stance_next.json` 경로. 그 JSON 을 프롬프트 끝에 붙인다(KR 설계 §2.2).
    일본 일간(`jp`)은 `data_commit`(실행 폴더 `inputs.json` 의 `input_commit`)이 늘 있어야 한다 — 작성자는 레포가 아니라
    그 커밋에서 꺼낸 `$D/root/` 만 읽었다. `notes_path` 는 작성자가 읽은 마지막 발행본 사본이다.
    """
    if section in WEEKLY_POST:
        if notes_path or data_commit or workspace or stance_next is not None:
            raise BundleError('주간 글은 --notes·--data-commit·--datadir·--stance-next 를 받지 않는다(근거는 작업 공간에서 싣는다)')
        return _build_weekly(root, section, date, html_path, out_dir, rid)
    if section not in POST_PATH or not DATE.match(date or ''):
        raise BundleError(f'모르는 시장이나 날짜: {section} {date}')
    data_dir = DATA_DIR[section]
    if section in NEWS_SECTIONS and not (data_commit and workspace):
        raise BundleError('뉴스 글은 근거 커밋(--data-commit)과 작업 공간(--datadir)이 둘 다 있어야 한다')
    if section == 'jp' and not data_commit:
        raise BundleError('일본 일간은 근거 커밋(--data-commit = inputs.json 의 input_commit)이 있어야 한다')
    stance = None
    if stance_next is not None:
        if section != 'kr':
            raise BundleError(f'새 판단(--stance-next)은 KR 일간에만 준다(받은 섹션: {section})')
        try:
            with open(stance_next, 'rb') as fh:
                raw = fh.read()
        except OSError as exc:
            raise BundleError(f'새 판단 파일을 읽지 못했다 — {exc}') from exc
        _parsed(raw, '새 판단 파일')
        stance = raw.decode('utf-8')
    if data_commit:
        commit = _git(root, 'rev-parse', '--verify', f'{data_commit}^{{commit}}')
        _git(root, 'cat-file', '-e', f'{commit}:{data_dir.rstrip("/")}')
        if section in NEWS_SECTIONS:
            _same_as_commit(root, commit, data_dir.rstrip('/'), workspace, date, section)
    else:
        commit = _git(root, 'rev-parse', 'HEAD')
        if _git(root, 'status', '--porcelain', '--', data_dir):
            raise BundleError(f'{data_dir} 가 HEAD 와 다르다 — 근거를 커밋에서 꺼낼 수 없다')
    post_path = POST_PATH[section].format(date=date)
    with open(html_path, encoding='utf-8') as fh:
        html = fh.read()
    os.makedirs(out_dir, exist_ok=True)
    post = os.path.join(out_dir, 'post.html')
    with open(post, 'w', encoding='utf-8') as fh:
        fh.write(html)
    gate._drop_contested(post)   # 발행 뒤 검토와 같게 — 쟁점 섹션은 별도 검증을 거친 생성물
    if section == 'us-news':
        text = news_prompt(post_path, date, notes=bool(notes_path))
    elif section == 'kr-news':
        text = kr_news_prompt(post_path, date, notes=bool(notes_path))
    elif section == 'jp':
        text = jp_daily_prompt(root, commit, post_path, date, notes=bool(notes_path))
    else:
        text = prompt(section, post_path, notes=bool(notes_path), stance_next=stance)
    entries = [('post.html', open(post, 'rb').read(), False), ('prompt.txt', text.encode('utf-8'), True)]
    if notes_path:
        with open(notes_path, 'rb') as fh:
            entries.append(('research_notes.md', fh.read(), True))
    files = {}
    for name, data, write in entries:
        if write:
            with open(os.path.join(out_dir, name), 'wb') as fh:
                fh.write(data)
        files[name] = _sha256(data)
    with open(html_path, 'rb') as fh:
        source_sha = _sha256(fh.read())
    manifest = {'request_id': rid or request_id(section, date), 'section': section, 'date': date,
                'post_path': post_path, 'data_commit': commit, 'files': files,
                'source_html_sha256': source_sha,
                'created_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    with open(os.path.join(out_dir, 'manifest.json'), 'w', encoding='utf-8') as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    return manifest


# ── 주간 3종(설계 weekly_prepub v1.4 §2.3·2.4) ──────────────────────────────────────────────

# US·KR 공용. 「묻는 것」 ①-⑥ 은 발행 뒤 정정의 실제 꼴(9-11월 정정 커밋 12개, 설계 §1)이다. 근거 안내는 묶음에 실제로 실은
# 경로만 적는다(`{evidence}`) — `gate.PROMPT` 는 근거 폴더를 통째로 가리켜 못 쓴다.
WEEKLY_PROMPT = """읽기 전용으로 검토만 해 줘. 파일을 고치지 말고 지적만 목록으로 돌려줘.

대상: `{post}` ({what} — 발행 전 초안)
근거 데이터: 같은 디렉터리에 레포 경로 그대로 놓았다 — 작성자가 읽은 판 그대로다(이 런이 만든 파일은 작업 공간의 판이다).
{evidence}기사 원문과 연구 원장은 없다. 「연구 판단 복기」 구간(생성된 표·문단)의 서술은 묻지 않는다.

**비교의 정본** — 같은 값이 여러 곳에 있으면 이것으로 가른다.
- 「이번 주 등락」과 성과표 = `{agg}`. 「며칠에 얼마」 = 원장 `{ledger}` 의 그 날짜 행 — 그날 일간 글의 숫자가 원장과 다르면
  두 값을 다 적는다.
- {prev}- 「직전 4주·12주」 = `data/period_scorecard.json` 의 `rollup`.
{extra}
아래 여섯 가지를 본다. 발행 뒤에 실제로 고친 꼴이다.
1. 「만·뿐·홀로·내내·모두·대부분」 같은 한정어 — 다른 자산·업종·종목·날에 반례가 없나.
2. 센 것 — 연속 거래일 수·개수·요일·배수·몫(「두 배」「절반」「대부분」).
3. 값의 주인 — 주간 값을 하루 문장에, 묶음(바스켓) 값을 그 안 일부 이름에, 일간 글의 값을 주간 값처럼 붙인 곳.
4. 수급의 주체·방향·몫 — 누가 사고 팔았나, 몇 거래일인가, 받아 낸 몫이 얼마인가.
5. 일간 글·원장에 없는 조건·트리거·관찰 기간, 일간 글과 다른 원인 — **그 주 일간 글 전체에서 찾아본 뒤에만** 「근거 없음」으로 적는다.
6. **집계·표 쪽** — 성과표 값이 원장의 직전 주 마지막 종가 → 이번 주 마지막 종가와 어긋나는 곳, 일간 글이 이상값이라 뺀 값을
   표가 실은 곳, 거래일이 빠진 합계, 표 라벨·일정표 날짜. 이 갈래는 지적 머리에 「집계·코드」라고 적는다 — 작성자가 아니라
   코드가 쓴 칸이다.

레이아웃·HTML·CSS는 보지 마. 별도 스크립트가 검사한다.
지적마다 «위치(절과 첫 문장) / 무엇이 틀렸나 / 무엇이 맞나(근거 파일과 값)»으로.
지적이 없으면 목록 자리에 「지적 없음」이라고만 적는다.
"""
WEEKLY_WHAT = {'us-weekly': '한국어 미국 증시 주간 인사이트', 'kr-weekly': '한국어 한국 증시 주간 정리'}
WEEKLY_LEDGER = {'us-weekly': 'data/history/market.jsonl', 'kr-weekly': 'kr/data/history/kr_market.jsonl'}
WEEKLY_EXTRA = {
    'us-weekly': ('- 포지션 표의 「전주 대비」 = `data/weekly_ext/{key}.insight.json` 의 `positioning[].lev_net_chg`.\n'
                  '- 「다음 주」 표에서 작성자가 더한 예고 일정(진단 파일의 `next_events`)은 작성자가 쓴 것이라 묶음 판에서 뺐다 —\n'
                  '  그 행은 그 주 일간 글(`posts/`)에 그 예고가 있는지로만 가른다. 진단의 `next_week` 는 일정 수집이 쓴 것이다.\n'),
    'kr-weekly': ('- 마지막 거래일의 수급은 원장에 아직 없을 수 있다 — `kr/data/kr_flows.json` 의 당일 잠정 값(`flows_provisional`)이\n'
                  '  그날의 근거다.\n'),
}
WEEKLY_PREV = ('「지난주 얼마」 = `{p}` (지난주 집계).\n', '지난주 집계 없음 — 「지난주」 값을 말하는 문장은 가르지 않는다.\n')

# 일본 주간 — 「묻는 것」은 정정 2곳의 꼴(016b1f14)뿐이라 근거가 얇다(설계 §5-4, 4주 뒤 다시 본다).
JP_WEEKLY_PROMPT = """읽기 전용으로 검토만 해 줘. 파일을 고치지 말고 지적만 목록으로 돌려줘.

대상: `{post}` (한국어 일본 시장 주간 — 발행 전 초안)
근거 데이터: 같은 디렉터리에 레포 경로 그대로 놓았다 — 작성자가 읽은 판 그대로다(이 런이 만든 진단이다).
{evidence}기사 본문은 없다 — 요약이 원문과 맞는지는 볼 수 없으니 묻지 않는다.

**비교의 정본.**
- 「이번 주 변화」 = `japan/data/{key}.json` 의 `chg_1w_bp`·`chg_4w_bp`(금리·스프레드), `pct_1w`·`pct_4w`(엔·주식),
  `flows.recent`(재무성 주간 증권투자).
- CFTC 「전주 대비」 = 이번 주 진단의 `positioning.lev_net_chg`·`lev_net_chg_4w`, 기준일 `positioning.date`. 두 주 진단의
  값을 빼서 다시 계산하지 마 — 두 주가 같은 기준일 판일 수 있다(그러면 차가 0 이다).
- {prev}
아래 세 가지를 본다. 발행 뒤에 실제로 고친 꼴이다.
1. 센 것 — 표의 행 수·지표 개수(예: 「여섯 지표」라고 썼는데 표는 7행).
2. 뉴스 요약(`summary_ko`)이 유보한 단계(검토·추진·가능성)를 글이 단정(재개·확정)한 곳.
3. 부호·기간·기준일 — `flows`의 +는 순매수다. 1주 값과 4주 값을 바꿔 쓴 곳을 찾는다.
   CFTC는 `positioning.date`와 비교일 `prev_date`·`four_back_date`를 대조한다. 요일이나 관측 간격을 가정하지 않는다.

레이아웃·HTML·CSS는 보지 마. 별도 스크립트가 검사한다.
지적마다 «위치(절과 첫 문장) / 무엇이 틀렸나 / 무엇이 맞나(근거 파일과 값)»으로.
지적이 없으면 목록 자리에 「지적 없음」이라고만 적는다.
"""
JP_WEEKLY_PREV = ('「지난주에는」(지난 글의 값·기준일) = `japan/data/{p}.json`, 지난주 글의 인용 = `japan/posts/{p}.html`.\n',
                  '지난주 자료 없음 — 「지난주에는」 문장은 가르지 않는다.\n')
EVIDENCE_DESC = {
    'recap_us.json': '그 주 US 일간 발행본의 날짜·헤드라인·섹션 요약·수치(작성자의 주 소스)',
    'recap_kr.json': '그 주 KR 일간 발행본의 날짜·헤드라인·섹션 요약·수치(작성자의 주 소스)',
    'data/weekly_ext/{key}.insight.json': '이번 주 진단(이례적 움직임·레짐·포지션·연준·다음 주 일정)',
    'data/period_scorecard.json': '기간 복기 스코어카드 — 판정·가중 점수·`rollup`',
    'data/history/period_scorecard.jsonl': '주간 스코어카드 이력',
    'data/weekly/{key}.json': '이번 주 집계 — 성과표의 정본',
    'kr/data/weekly/{key}.json': '이번 주 집계 — 성과표의 정본',
    'data/history/market.jsonl': '일별 시세 원장(그 날 발행본이 인쇄한 종가)',
    'kr/data/history/kr_market.jsonl': '일별 시세·수급 원장',
    'data/history/macro.jsonl': '매크로 등급·레짐 이력',
    'data/history/releases.jsonl': '지표 발표 원장',
    'data/history/close_check.jsonl': '종가 대조 기록',
    'kr/data/kr_flows.json': '마지막 수집일의 투자자별 수급(당일 잠정 포함)',
    'data/weekly/{pk}.json': '지난주 집계',
    'kr/data/weekly/{pk}.json': '지난주 집계',
    'japan/data/{key}.json': '이번 주 진단(금리·엔·주식·재무성 증권투자·CFTC·다음 주 일정). brokers가 있으면 기관별 근거와 결론, 작성자와 발행일, 연결된 원문을 해당 요약과 대조한다',
    'japan/data/{key}.news.json': '이번 주 뉴스 후보(제목·주소·`summary_ko`) — 「이번 주 뉴스」 기사 문단은 그 기사의 `summary_ko` 를 옮긴 것',
    'japan/data/{pk}.json': '지난주 진단',
    'japan/posts/{pk}.html': '지난주 글',
    'posts/{day}.html': '그 주 US 일간 발행본',
    'weekly/{pk}.html': '직전 주에 제시한 판단과 조건의 원문',
    'data/weekly_ext/{key}.json': '주간 외부 원자료와 수집 시각(generated)',
    'kr/posts/{day}.html': '그 주 KR 일간 발행본',
}


def _ws_bytes(root, rel):
    p = os.path.join(root, rel)
    if not os.path.isfile(p):
        return None
    with open(p, 'rb') as fh:
        return fh.read()


def _strip_writer_keys(raw, keys, rel):
    obj = _parsed(raw, f'작업 공간 {rel}')
    if not isinstance(obj, dict):
        raise BundleError(f'작업 공간 {rel} 이 JSON 객체가 아니다')
    for k in keys:
        obj.pop(k, None)
    # 진단 파일을 쓰는 꼴 그대로(build_weekly_insight — indent=1, ensure_ascii=False) — 칸 하나만 빠진 판
    return json.dumps(obj, ensure_ascii=False, indent=1).encode('utf-8')


def weekly_evidence(root, section, date):
    """→ (실을 [(레포 경로, 바이트)], 지난주가 실렸나, 키, 지난주 키). 표 `WEEKLY_EVIDENCE` 그대로 — 어긋나면 BundleError."""
    key = week_key(date)
    pk = week_key((dt.date.fromisoformat(date) - dt.timedelta(days=7)).isoformat())
    head = _git(root, 'rev-parse', 'HEAD')
    days = ()
    if section in WEEKLY_AGG:
        agg_rel = WEEKLY_AGG[section].format(key=key)
        agg_raw = _ws_bytes(root, agg_rel)
        if agg_raw is None:
            raise BundleError(f'이번 주 집계 {agg_rel} 이 작업 공간에 없다')
        agg = _parsed(agg_raw, f'작업 공간 {agg_rel}')
        try:
            start, end = dt.date.fromisoformat(agg['start_date']), dt.date.fromisoformat(agg['end_date'])
        except (KeyError, TypeError, ValueError) as exc:
            raise BundleError(f'{agg_rel} 의 start_date·end_date 를 읽지 못했다') from exc
        days = tuple((start + dt.timedelta(days=i)).isoformat() for i in range((end - start).days + 1))
    if section == 'us-weekly':
        # Late US weeklies can include a dated follow-up on the next week’s sessions.
        friday = dt.date.fromisoformat(date)
        days += tuple((friday + dt.timedelta(days=i)).isoformat() for i in range(3, 8))
    out, prev = [], False
    for tmpl, how in WEEKLY_EVIDENCE[section]:
        rels = [tmpl.format(day=d) for d in days] if how == 'days' else [tmpl.format(key=key, pk=pk)]
        for rel in rels:
            mine = _ws_bytes(root, rel)
            if how == 'ws':
                if mine is None:
                    raise BundleError(f'작업 공간에 {rel} 이 없다 — 작성자 입력이다')
                strip = WRITER_KEYS.get(tmpl)
                out.append((rel, _strip_writer_keys(mine, strip, rel) if strip else mine))
                continue
            theirs = _blob(root, head, rel)
            if how in ('opt', 'days') and mine is None and theirs is None:
                continue
            if how == 'prev' and theirs is None:
                continue
            if theirs is None:
                raise BundleError(f'{rel} 이 HEAD({head[:8]})에 없다')
            if mine != theirs:
                raise BundleError(f'작업 공간 {rel} 이 HEAD({head[:8]})와 다르다 — 검토기가 다른 자료와 맞댄다')
            out.append((rel, mine))
            prev = prev or how == 'prev'
    if len(out) > EVIDENCE_MAX:
        raise BundleError(f'근거 파일이 {len(out)}개 — 러너가 받는 {EVIDENCE_MAX}개를 넘는다')
    return out, prev, key, pk


def _evidence_lines(section, files, key, pk):
    tmpls = {}
    for tmpl, _ in WEEKLY_EVIDENCE[section]:
        tmpls[tmpl.format(key=key, pk=pk, day='{day}')] = EVIDENCE_DESC[tmpl]
    lines, days, later = [], [], []
    for rel, _ in files:
        if re.fullmatch(r'(?:kr/)?posts/\d{4}-\d{2}-\d{2}\.html', rel):
            if section == 'us-weekly' and week_key(rel[6:-5]) != key:
                later.append(rel)
            else:
                days.append(rel)
            continue
        lines.append(f'- `{rel}` — {tmpls[rel]}.\n')
    if days:
        folder = days[0].rsplit('/', 1)[0]
        lines.append(f'- `{folder}/` 의 {len(days)}편({", ".join(d.rsplit("/", 1)[1][:-5] for d in days)}) — 그 주 일간 발행본 원문.\n')
    if later:
        lines.append(f'- 사후 확인 전용 — 다음 주 일간 발행본 {", ".join(later)}. '
                     '원고에 후속 점검 시점이 명시된 경우에만 그 시점까지 확인할 수 있었던 사실을 대조한다. '
                     '해당 주의 실적이나 당시 전망의 근거로 쓰지 않는다.\n')
    return ''.join(lines)


def weekly_prompt(section, post, files, prev, key, pk):
    ev = _evidence_lines(section, files, key, pk)
    if section == 'jp-weekly':
        body = JP_WEEKLY_PROMPT.format(post=post, evidence=ev, key=key,
                                       prev=(JP_WEEKLY_PREV[0].format(p=pk) if prev else JP_WEEKLY_PREV[1]))
    else:
        agg = WEEKLY_AGG[section].format(key=key)
        p = agg.replace(key, pk)
        body = WEEKLY_PROMPT.format(post=post, what=WEEKLY_WHAT[section], evidence=ev, agg=agg,
                                    ledger=WEEKLY_LEDGER[section],
                                    prev=(WEEKLY_PREV[0].format(p=p) if prev else WEEKLY_PREV[1]),
                                    extra=WEEKLY_EXTRA[section].format(key=key))
    return body + PREPUB_STYLE_PROMPT.format(
        n=gate.STYLE_FINDINGS_MAX, record=RECORD_ONLY_MAX, kinds='·'.join(f'「{k}」' for k in PREPUB_KINDS),
        head=gate.STYLE_FINDINGS_HEAD)


def _build_weekly(root, section, date, html_path, out_dir, rid=None):
    """주간 — 글·프롬프트 + 근거 `ev01`…(작업 공간의 바이트). `manifest.evidence = [[이름, 레포 경로], …]`, 해시는
    `files` 에 다른 파일과 같이 — 러너(`run_review.verify_bundle`)가 맞대고 `assemble.py` 가 닫힌 경로 표에 놓는다."""
    if not DATE.match(date or ''):
        raise BundleError(f'모르는 날짜: {date}')
    try:
        friday = dt.date.fromisoformat(date).weekday() == 4
    except ValueError:
        friday = False
    if not friday:
        raise BundleError(f'주간의 날짜 칸은 그 주 ISO 금요일이다 — routine_due.py week-friday <KEY> (받은 값: {date})')
    files_ev, prev, key, pk = weekly_evidence(root, section, date)
    post_rel = post_path(section, date)
    if any(rel == post_rel for rel, _ in files_ev):
        raise BundleError(f'근거 경로가 글 경로와 같다: {post_rel}')
    with open(html_path, encoding='utf-8') as fh:
        html = fh.read()
    os.makedirs(out_dir, exist_ok=True)
    post = os.path.join(out_dir, 'post.html')
    with open(post, 'w', encoding='utf-8') as fh:
        fh.write(html)
    gate._drop_contested(post)
    text = weekly_prompt(section, post_rel, files_ev, prev, key, pk)
    entries = [('post.html', open(post, 'rb').read(), False), ('prompt.txt', text.encode('utf-8'), True)]
    evidence = []
    for i, (rel, data) in enumerate(files_ev, 1):
        name = f'ev{i:02d}'
        evidence.append([name, rel])
        entries.append((name, data, True))
    files = {}
    for name, data, write in entries:
        if write:
            with open(os.path.join(out_dir, name), 'wb') as fh:
                fh.write(data)
        files[name] = _sha256(data)
    with open(html_path, 'rb') as fh:
        source_sha = _sha256(fh.read())
    manifest = {'request_id': rid or request_id(section, date), 'section': section, 'date': date,
                'post_path': post_rel, 'data_commit': _git(root, 'rev-parse', 'HEAD'), 'files': files,
                'evidence': evidence, 'source_html_sha256': source_sha,
                'created_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    with open(os.path.join(out_dir, 'manifest.json'), 'w', encoding='utf-8') as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    return manifest
