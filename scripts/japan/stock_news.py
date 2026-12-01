"""일본 일간 ① — 기여 묶음 종목의 「왜」 근거 기사 (2026-12-02).

야후 파이낸스(일본) 종목 뉴스 목록 `/quote/<code>.T/news` → 기사 상세의 `datePublished`·설명문. **설명문(meta
description)에 그 종목 코드가 `<9984>` 꼴로 박힌 기사만** 근거다 — 종목 페이지 목록에는 다른 회사 기사(리쿠르트
페이지의 TBS·덴쓰)와 순위표·기술 신호 기사(업종 등락 순위·파라볼릭·MACD)가 섞이는데, 그런 기사의 설명문에는
그 코드가 없다(12/02 실측). 종목 자신의 약칭은 페이지에 없어 이름 글자로는 맞추지 않는다.

- 시간 창: (직전 세션 16:30, 세션 16:30] JST — 장 마감 뒤 기사는 그날의 이유가 될 수 없다.
- 묶음 기사(「動いた株・出来た株」「話題株ピックアップ」)는 그 종목 줄만 — 줄 머리의 장중 가격·등락은 버린다
  (닌텐도 줄 「8643 -343」, 종가는 8719).
- 근거 글은 저장소에 넣지 않는다(본문 폴더만). 저장하는 것은 제목·매체·시각·한국어 요약이다.
Pure — 네트워크 없음.
"""
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
CUT = '16:30'
MEDIA = ('株探ニュース', 'フィスコ', 'トレーダーズ・ウェブ', 'ウエルスアドバイザー', '時事通信', 'ロイター',
         '日本経済新聞', 'ブルームバーグ', 'アイフィス株予報')
# 순위표·기술 신호·점수표 — 설명문에 코드가 있어도 이유가 아니다
ROUTINE = re.compile(r'ランキング|騰落|パラボリック|ＭＡＣＤ|MACD|移動平均|25日線|２５日線|一目均衡表|雲抜け|銘柄カルテ|'
                     r'スクリーニング|特別気配|経常予想')
MAX_DETAILS = 6          # 종목마다 상세를 여는 최대 수
_FLIGHT = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', re.S)


def _payload(html):
    return ''.join(_FLIGHT.findall(html or '')).replace('\\"', '"')


def _unescape(s):
    try:
        return json.loads(f'"{s}"')
    except ValueError:
        return s


def parse_list(html):
    """목록 페이지 → [{headline, link, media, create_time, paid}]."""
    t = _payload(html)
    out = []
    for m in re.finditer(r'\{"headline":"([^"]+)","link":"(/news/detail/[0-9a-z]+)","mediaName":"([^"]+)"'
                         r'.*?"createTime":"([^"]+)","isPaidArticle":(true|false)', t):
        out.append({'headline': _unescape(m.group(1)), 'link': m.group(2), 'media': _unescape(m.group(3)),
                    'create_time': m.group(4), 'paid': m.group(5) == 'true'})
    return out


def parse_detail(html):
    """상세 페이지 → {published, description} | None."""
    # JSON-LD 는 맨 따옴표, 비행 페이로드는 \" — 둘 다 받는다
    pub = re.search(r'\\?"datePublished\\?"\s*:\s*\\?"([^"\\]+)', html or '')
    desc = re.search(r'<meta name="description" content="([^"]*)"', html or '')
    if not pub or not desc:
        return None
    import html as _h
    return {'published': pub.group(1), 'description': _h.unescape(desc.group(1))}


def in_window(published, session, prev, cut=CUT):
    try:
        ts = datetime.fromisoformat(published).astimezone(JST)
    except (TypeError, ValueError):
        return False
    hh, mm = map(int, cut.split(':'))
    lo = datetime.fromisoformat(prev).replace(hour=hh, minute=mm, tzinfo=JST)
    hi = datetime.fromisoformat(session).replace(hour=hh, minute=mm, tzinfo=JST)
    return lo < ts <= hi


def _md(iso):
    d = datetime.fromisoformat(iso)
    return f'{d.month}/{d.day}'


def worth_opening(item, session, prev):
    """상세를 열 후보 — 허용 매체, 순위표가 아님, 목록 시각이 세션·직전 세션(오늘 기사는 「HH:MM」)."""
    ct = item['create_time']
    recent = bool(re.fullmatch(r'\d{1,2}:\d{2}', ct)) or ct in (_md(session), _md(prev))
    return item['media'] in MEDIA and not ROUTINE.search(item['headline']) and recent


_CODE = '<{code}>'
# 줄 머리의 가격 조각 — 「6145 +545」「6,145円 +545 円 (+9.7%) 11:30現在 東証プライム」 를 하나씩 뗀다
_PRICE_TOKEN = re.compile(r'^[ \t　]*(?:\d{1,2}:\d{2}現在|[+\-−]?[\d,]+(?:\.\d+)?(?:[ \t　]*円)?(?=[\s　]|$)|'
                          r'\([+\-−]?[\d.]+%\)|東証\S*|カ(?=[\s　]|$)|[+\-−](?=[\s　]|$))')


def _strip_price_head(body):
    while True:
        m = _PRICE_TOKEN.match(body)
        if not m or not m.group(0).strip():
            return body.strip()
        body = body[m.end():]


def evidence(description, code):
    """설명문에서 그 종목 대목 → (kind, 글) | None. 코드 표식이 없으면 None.
    묶음 기사(`*이름<코드>` / `■이름 <코드>` 줄)는 그 줄만, 가격 머리를 떼고. 단독 기사는 코드가 든 문장부터 두 문장."""
    text = unicodedata.normalize('NFKC', description or '').replace('\\n', '\n')
    mark = _CODE.format(code=code)
    at = text.find(mark)
    if at < 0:
        return None
    line_start = max(text.rfind('\n*', 0, at), text.rfind('\n■', 0, at), -1)
    head = text[line_start + 1:at] if line_start >= 0 else text[max(0, at - 30):at]
    if head.lstrip().startswith(('*', '■')) or text.lstrip().startswith(('*', '■')) and line_start < 0:
        rest = text[at + len(mark):]
        nxt = re.search(r'\n\s*\n\s*[*■]|\n[*■]', rest)
        body = rest[:nxt.start()] if nxt else rest
        # 첫 줄 = 가격 줄(「6145 +545」) — 가격 조각만 떼고, 남는 게 없으면 다음 줄부터가 이유다
        first, _, more = body.partition('\n')
        body = ' '.join(x for x in (_strip_price_head(first), more.replace('\n', ' ').strip()) if x)
        name = head.strip().lstrip('*■').strip()
        return ('roundup', f'{name}: {body}') if body else None
    start = max(text.rfind('。', 0, at) + 1, 0)
    sents = re.findall(r'[^。]*。?', text[start:])
    snippet = ''.join(s for s in sents[:2] if s).strip()
    return ('single', snippet) if snippet else None


def guid(link, code):
    """기사 × 종목 — 묶음 기사 하나가 두 종목의 근거가 된다(12/02 시운전: 소프트뱅크그룹·이비덴이 같은 「動いた株」)."""
    return hashlib.sha1(f'{link}#{code}'.encode('utf-8')).hexdigest()[:16]


def row(code, item, detail, kind, url_base='https://finance.yahoo.co.jp'):
    return {'guid': guid(item['link'], code), 'code': code, 'title': item['headline'], 'media': item['media'],
            'published': detail['published'], 'url': url_base + item['link'], 'paid': item['paid'], 'kind': kind}


SYSTEM_REASON = (
    '너는 일본 주식 기사에서 한 종목이 그날 움직인 이유만 뽑아 한국어로 옮기는 편집자다. '
    '입력은 기사 제목과 그 종목에 관한 대목이다. 그 대목이 말하는 이유를 한국어 한두 문장으로 쓴다. '
    '주가·등락률·목표주가·금액 같은 숫자는 하나도 쓰지 않는다. 대목에 없는 해석·전망은 덧붙이지 않는다. '
    '이유가 적혀 있지 않으면 「대목에 이유가 적혀 있지 않다.」 한 문장만 쓴다. 일본어 글자를 남기지 않는다.')
NO_REASON = '대목에 이유가 적혀 있지 않다'
