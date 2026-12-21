"""일본 일간 — 절 순서·표·조립 (2026-10-27).

작성자는 절 산문만 쓰고 표는 여기서 만든다. 본문 계약: 머리 카드(h1 하나) 뒤에 `data-section` 절을
`order(event_day)` 순서로, 표 자리에 `<!--T:이름-->`. 순서는 코드가 정한다 — 그날 major 결과 공표가
있으면 매크로 절이 첫 절(`comment` — 전략 코멘트, 2026-12-07 세션부터 「시장 판단 및 전략」) 바로 다음으로 온다(사용자 결정: A 배치 + C 규칙).
값마다 기준일이 다르다 — JGB 는 직전 세션, 콜은 BOJ 최신 관측일, 엔은 16:30 JST 컷. 표가 그 날짜를 단다.
"""
import re
from datetime import date

from japan import daily_b as B
from japan import daily_board as MB
from japan import daily_calendar as CAL
from japan import daily_contrib as CB
from japan import daily_facts as FX
from japan import daily_index as IX
from japan import daily_perf as PF
from japan import daily_rates as RT
from scripts.common import judgment as J      # 「시장 판단 및 전략」 적용일(2026-12-04) — 이 한 경로로만 읽는다
from scripts.common import post_shell as S
from scripts.common.hidden import VOID            # 빈 요소 목록은 숨김 판정 공용 모듈과 하나다
from scripts.common import signcolor
from us.weekly_insight import _c, _e, _table

SECTIONS = ('comment', 'today', 'equity', 'bonds', 'yen', 'macro', 'news', 'next')
TITLES = {'comment': '전략 코멘트', 'today': '오늘의 장', 'equity': '주식', 'bonds': '채권',
          'yen': '엔화', 'macro': '매크로', 'news': '일본 경제 뉴스', 'next': '향후 확인 일정'}
# 텔레그램 한 채널의 일본 관련 메모(2026-11-15) — 실을 것이 있는 날만, 뉴스 절 바로 뒤에 하나.
# 모양·내용은 common/telegram_gate.py (layout 'jp') 가 본다. 제목은 그쪽 NEWS_TITLE 과 같다.
OPTIONAL = ('views', 'boj')
TITLES['views'] = '증권사 견해·시장 의견'
# 일본은행 결정회의 문서가 새로 나온 날만(2026-11-27) — 전략 코멘트 바로 뒤. 의무는 common/cb_events.due_events,
# 내용은 japan/daily_gate.py 의 boj 절 검사(common/cb_gate)가 본다.
TITLES['boj'] = '일본은행'
CB_CSS = ('\n.cb-quote { border-left: 3px solid #0064FF; background: #F7F9FC; border-radius: 0 12px 12px 0;'
          ' padding: 14px 16px; margin: 14px 0; }\n'
          '.cb-quote blockquote { margin: 0 0 8px; font-size: 14px; line-height: 1.65; color: #333D4B;'
          ' font-style: normal; }\n'
          '.cb-quote .cb-trans { margin: 0 0 6px; font-weight: 600; color: #191F28; }\n'
          '.cb-quote .caption { margin: 0; }\n'
          '.cb-idea { border: 1px solid #E5E8EB; border-radius: 12px; padding: 14px 16px; margin: 12px 0; }\n'
          '.cb-idea [data-invalidation] { margin-bottom: 0; color: #6B7684; }\n')


def judgment_layout(html, session):
    """'new' | 'old' | 'missing' — `comment` 절이 「시장 판단 및 전략」 계약을 따르는가(2026-12-04, `common/judgment.py`).
    그 제목 `<h2>` 이 있으면 날짜와 상관없이 새 계약, 적용일(`J.REQUIRED_FROM`) 이후 세션은 의무. 옛 글은 'old'."""
    return J.layout(html, session)


def titles(session):
    """그 세션의 절 제목 — 적용일 이후 세션은 `comment` 가 「시장 판단 및 전략」. 옛 세션은 `TITLES` 그대로."""
    return dict(TITLES, comment=J.TITLE) if J.required(session) else TITLES


_VIEWS_OPEN = re.compile(r'<section\b[^>]*\bdata-section="views"[^>]*>')
PLACEHOLDERS = {'equity': ('indices', 'sectors'), 'bonds': ('jgb',), 'yen': ('fx',),
                'macro': ('macro',), 'next': ('next',)}
BRAND = 'Japan Market Daily'
BOJ_CREDIT = ('This service uses the API provided by the "Bank of Japan Time-Series Data Search." '
              'The Bank of Japan does not guarantee the content of the service.')
WEEKLY_FX_NOTE = '주간 보고서의 달러/엔은 뉴욕 16:00 기준이라 값이 다르다.'

_SEC = re.compile(r'<section\b[^>]*\bdata-section="([a-z]+)"[^>]*>(.*?)</section>', re.S)
_H2 = re.compile(r'<h2\b[^>]*>(.*?)</h2>', re.S)


def order(event_days, boj=False):
    """절 순서. `boj` = 그날 실을 일본은행 이벤트가 있다 — 전략 코멘트 바로 뒤에 일본은행 절."""
    if not event_days:
        out = SECTIONS
    else:
        out = ('comment', 'macro') + tuple(s for s in SECTIONS if s not in ('comment', 'macro'))
    return out[:1] + ('boj',) + out[1:] if boj else out


def day_ko(iso):
    """'2026-10-23' → '10월 23일'. 월간 기간('2026-09')은 '9월'."""
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', iso or ''):
        d = date.fromisoformat(iso)
        return f'{d.month}월 {d.day}일'
    if re.fullmatch(r'\d{4}-\d{2}', iso or ''):
        return f'{int(iso[5:])}월'
    return iso or '—'


def _num(v, digits=2, unit=''):
    return '—' if v is None else f'{v:,.{digits}f}{unit}'


def _t_indices(d):
    nk, tp = d['indices']['nikkei'], d['indices']['topix_etf']
    rows = [['닛케이 225', _num(nk.get('value')), _c(nk.get('chg_pct'), '%')],
            [_e(tp.get('label') or 'TOPIX ETF(1306)'), _num(tp.get('value'), 1), _c(tp.get('chg_pct'), '%')]]
    return _table(['', f'{day_ko(d["session"])} 종가', f'{day_ko(d["prev_session"])} 대비'], rows,
                  '닛케이 225 는 일본경제신문사 공표 종가. TOPIX 는 상장 ETF(1306)로 본다 — 지수 자체가 아니다.')


def _t_sectors(d):
    ok = [s for s in d.get('sectors') or [] if s.get('ok') and s.get('value') is not None]
    ok.sort(key=lambda s: -(s.get('chg_pct') if s.get('chg_pct') is not None else -999))
    rows = [[_e(s['name_ko']), _c(s.get('chg_pct'), '%')] for s in ok]
    missing = len(d.get('sectors') or []) - len(ok)
    cap = 'TOPIX 17개 업종 ETF(1617~1633) 종가 기준.'
    if missing:
        cap += f' 세션 종가를 확인하지 못한 {missing}개 업종은 뺐다.'
    if not rows:
        return f'<p class="caption">{cap}</p>'
    return _table(['업종', f'{day_ko(d["prev_session"])} 대비'], rows, cap)


def jgb_source(d):
    """실린 JGB 행들의 출처 — 전부 'naver' 면 'naver', 아니면 'mof'(옛 스냅샷은 `source` 가 없다)."""
    srcs = {r.get('source') for r in (d.get('jgb') or {}).values() if isinstance(r, dict)}
    return 'naver' if srcs == {'naver'} else 'mof'


JGB_CAPTION = {
    'mof': 'JGB 는 재무성 커브(다음 영업일 게시), 콜은 일본은행 시계열 — 오늘 값이 아니다. 금리 상승은 빨강.',
    'naver': ('JGB 는 네이버증권 지표물 도쿄 마감 호가(재무성 커브와 정의가 달라 수 bp 다를 수 있다), '
              '콜은 일본은행 시계열 최신 관측일. 금리 상승은 빨강.'),
}
JGB_CREDIT = {'mof': 'JGB 는 재무성', 'naver': 'JGB 는 네이버증권'}


def _t_jgb(d):
    rows = []
    for t in ('2Y', '5Y', '10Y', '30Y'):
        r = (d.get('jgb') or {}).get(t)
        if not r:
            continue
        rows.append([f'JGB {t[:-1]}년', _num(r['value'], 3, '%'),
                     _c(r.get('chg_bp'), 'bp', 1, invert=True), _e(day_ko(r['period']))])
    call = d.get('call_rate')
    if call:
        rows.append(['무담보 콜 O/N', _num(call['value'], 3, '%'), '—', _e(day_ko(call['period']))])
    if not rows:
        return '<p class="caption">JGB·콜금리 기준 값을 확인하지 못했다.</p>'
    return _table(['', '금리', '변화', '기준일'], rows, JGB_CAPTION[jgb_source(d)])


def _t_fx(d):
    fx = d.get('fx') or {}
    rows = []
    for key in ('usdjpy', 'eurjpy', 'krw_per_100jpy'):
        r = fx.get(key)
        if r:
            rows.append([_e(r['label']), _num(r['value'], 2), _c(r.get('chg_pct'), '%')])
    if not rows:
        return '<p class="caption">16:30 JST 환율을 확인하지 못했다.</p>'
    return _table(['', f'{day_ko(d["session"])} 16:30 JST', f'{day_ko(d["prev_session"])} 같은 시각 대비'],
                  rows, f'5분봉 16:30 JST 종가. {WEEKLY_FX_NOTE}')


def _t_macro(d):
    rows, sched = [], False
    for m in d.get('macro') or []:
        if m['status'] == 'released':
            rows.append([_e(m['name_ko']), _e(day_ko(m['period'])), _num(m['value'], 2),
                         _num(m.get('prev_value'), 2), _c(m.get('yoy'), '%', 1)])
        elif m['status'] == 'pending':
            rows.append([_e(m['name_ko']), '—', '발표 예정·시계열 미반영', '—', '—'])
        elif m['status'] == 'fetch_failed':
            rows.append([_e(m['name_ko']), '—', '시계열 조회 실패', '—', '—'])
        else:
            rows.append([_e(m['name_ko']), '—', '일정', '—', '—'])
            sched = True
    if not rows:
        # 빈 표는 「일본에 발표가 없었다」가 아니다 — 행은 확인해 둔 일정표(calendar_daily.json)의 오늘 release 행에서만
        # 나오고, BOJ 조회가 실패해도 그 행은 남는다(collect_japan_daily._macro). 그 범위를 넘어 단정하면 내각부
        # 경기동향지수가 나온 날 본문과 모순된다(2026-11-09 발행본). 옛 수집기는 조회 실패 때 행을 비웠으므로
        # 일정표에 오늘 발표가 있는데 행이 없으면 「없다」고 쓰지 않는다(옛 스냅샷 재조립).
        if any(e.get('kind') == 'release' for e in (d.get('calendar') or {}).get('today') or []):
            return '<p class="caption">오늘 일정표에 잡힌 발표를 이 표에 싣지 못했다.</p>'
        return '<p class="caption">확인해 둔 발표 일정표에 오늘 잡힌 일본 지표가 없다.</p>'
    # 일정 행(series 없음)은 총무성 CPI·내각부 GDP 처럼 일본은행 밖 발표일 수 있다 — 값의 출처와 일정의 출처를 가른다
    note = ('값은 일본은행 시계열, 「일정」 행은 각 기관 공표 일정 기준.' if sched else '일본은행 시계열 기준.')
    return _table(['지표', '기간', '값', '직전', '전년 대비'], rows, note + ' 시장 예상치는 싣지 않는다.')


def _t_next(d):
    rows = [[_e(day_ko(e['date'])), _e(e.get('time_jst') or '—'), _e(e['name_ko'])]
            for e in (d.get('calendar') or {}).get('upcoming') or []]
    if not rows:
        # 「일정이 없다」고 단정하지 않는다 — 일정표는 원출처에서 확인한 것만 담고 결산·부처 발표는 빠질 수 있다.
        # 본문이 13일 결산을 적은 바로 뒤에 「일정이 없다」가 붙어 앞뒤가 어긋났다(2026-11-12 발행본).
        return '<p class="caption">확인해 둔 발표 일정표에는 앞으로 2주 안에 잡힌 일본 지표가 없다.</p>'
    return _table(['날짜', '시각(JST)', '일정'], rows, '원출처 공표 일정 기준.')


def render_tables(d):
    if FX.is_v2(d):
        out = {'indices': _t_indices_v2(d), 'sectors': _t_sectors_v2(d), 'jgb': _t_jgb_v2(d), 'fx': _t_fx(d),
               'macro': _t_macro_v2(d), 'next': _t_next_v2(d)}
        if CB.is_on(d):                     # 기여도 날만 — 그 밖의 날 조립본은 바이트 그대로
            out['contrib'] = _t_contrib(d)
        if PF.has_perf(d):                  # 업종 기간 막대가 있는 스냅샷만 — 빈 조각이면 자리만 지운다
            out['perf'] = _t_perf(d)
        if RT.has_six(d):                   # 여섯 만기 판만 금리 곡선 — 빈 조각이면 자리만 지운다
            out['jgbcurve'] = _t_jgbcurve(d)
        return out
    return {'indices': _t_indices(d), 'sectors': _t_sectors(d), 'jgb': _t_jgb(d), 'fx': _t_fx(d),
            'macro': _t_macro(d), 'next': _t_next(d)}


# ── 2판(`schema: 2`) 표 — TOPIX·업종·스프레드는 `facts` 에서만 (2026-11-19) ─────────────
# 옛 스냅샷(schema 없음)은 위의 옛 함수 그대로다 — 다시 조립해도 바이트가 같다(시험이 고정한다).
# 부호와 색은 표시값이 아니라 `direction`(반올림 전 차의 부호)을 따른다 — −0.00% 도 내린 것이다(13회차).

def _cd(value, direction, unit, digits, invert=False, color=True):
    if value is None:
        return '—'
    mark = '+' if direction and direction > 0 else '-' if direction and direction < 0 else ''
    text = f'{mark}{abs(value):.{digits}f}{unit}'
    if not color or not direction:
        return text
    cls = 'pos' if (direction > 0) != invert else 'neg'
    return f'<span class="{cls}">{text}</span>'


def _t_indices_v2(d):
    nk = d['indices']['nikkei']
    it = FX.items(d)
    ok = FX.blocks(d).get('topix') == 'current'
    close, chg = it.get('topix.close') or {}, it.get('topix.chg_pct') or {}
    rows = [['닛케이 225', _num(nk.get('value')), _c(nk.get('chg_pct'), '%')],
            ['TOPIX', _num(close.get('value')) if ok else '—',
             _cd(chg.get('value'), chg.get('direction'), '%', 2) if ok else '—']]
    head = ['', f'{day_ko(d["session"])} 종가', f'{day_ko(d["prev_session"])} 대비']
    cap = '닛케이 225 는 일본경제신문사, TOPIX 는 일본거래소그룹(JPX) 공표 종가(네이버증권과 대조).'
    if B.has_b(d):
        head += [f'{n}거래일' for n in B.RET_N] + ['평소 대비']
        for row, a in zip(rows, ('nikkei', 'topix')):
            row += [_b_cell(d, f'b.{a}.ret{n}', '%', 2) for n in B.RET_N] + [_b_usual(d, f'b.{a}.usual')]
        cap += B_IDX_CAPTION
    return _table(head, rows, cap)


def _t_sectors_v2(d):
    try:
        rows = FX.sector_rows(d)
    except (KeyError, TypeError):
        rows = []          # 블록은 current 인데 항목이 빠진 스냅샷 — 생성 문장도 「확인하지 못해」로 간다
    if not rows:
        return ''          # 업종 블록이 무효면 표를 싣지 않는다 — 생성 문장이 「확인하지 못해 싣지 않는다」를 말한다
    body = [[_e(r['name_ko']), _num(r['close']), _cd(r['chg_pct'], r['direction'], '%', 2)] for r in rows]
    head = ['업종', f'{day_ko(d["session"])} 종가', f'{day_ko(d["prev_session"])} 대비']
    cap = 'TOPIX-17 업종지수(일본거래소그룹 공표) 기준.'
    if B.has_b(d):
        head += [f'TOPIX 대비 {n}거래일' for n in B.RET_N]
        for row, r in zip(body, rows):
            row += [_b_cell(d, f'b.sector.{r["key"]}.rel{n}', '%p', 2) for n in B.RET_N]
        cap += B_SEC_CAPTION
    return _table(head, body, cap)


def _t_jgb_v2(d):
    rows = []
    has_b = B.has_b(d)
    six = RT.has_six(d)                 # 여섯 만기 판(2026-12-03~)만 20·40년 줄 — 옛 판은 네 만기 그대로(바이트 같음)
    gap = []
    for t in (RT.TENORS if six else RT.CORE):
        r = (d.get('jgb') or {}).get(t)
        if not r:
            if six:
                gap.append(t)
                rows.append([f'JGB {t[:-1]}년', '—', '—', '—'] + (['—'] * len(B.BP_N) if has_b else []))
            continue
        rows.append([f'JGB {t[:-1]}년', _num(r['value'], 3, '%'),
                     _c(r.get('chg_bp'), 'bp', 1, invert=True), _e(day_ko(r['period']))]
                    + ([_b_cell(d, f'b.jgb.{t}.chg{n}', 'bp', 1, invert=True) for n in B.BP_N] if has_b else []))
    call = d.get('call_rate')
    if call:
        rows.append(['무담보 콜 O/N', _num(call['value'], 3, '%'), '—', _e(day_ko(call['period']))]
                    + (['—'] * len(B.BP_N) if has_b else []))
    if not rows:
        return '<p class="caption">JGB·콜금리 기준 값을 확인하지 못했다.</p>'
    it, b = FX.items(d), FX.blocks(d).get('curve') or {}
    for seg, _, _ in RT.SEGMENTS:
        lvl, chg = it.get(f'curve.{seg}.spread_bp') or {}, it.get(f'curve.{seg}.chg_bp') or {}
        st = b.get(seg, 'invalid')
        extra = [_b_cell(d, f'b.curve.{seg}.chg{n}', 'bp', 1, color=False) for n in B.BP_N] if has_b else []
        if st == 'invalid' or lvl.get('value') is None:
            rows.append([f'{RT.SEGMENT_KO[seg]} 스프레드', '—', '—', '—'] + extra)
            continue
        move = _cd(chg.get('value'), chg.get('direction'), 'bp', 1, color=False) if st == 'current' else '—'
        rows.append([f'{RT.SEGMENT_KO[seg]} 스프레드', f'{lvl["value"]:.1f}bp', move, _e(day_ko(lvl['observation_date']))]
                    + extra)
    head, cap = ['', '금리', '변화', '기준일'], JGB_CAPTION[jgb_source(d)]
    if has_b:
        head += [f'{n}거래일 변화' for n in B.BP_N]
        cap += B_JGB_CAPTION
    if gap:
        cap += f' {"·".join(f"{t[:-1]}년" for t in gap)}은 확인하지 못해 비웠다.'
    return _table(head, rows, cap)


# ── 금리 곡선 그림(2026-12-03) — `daily_rates.has_six` 판만. 미국 일간 곡선과 같은 모양(오늘 실선 · 1주 전 점선) ──
# 그림 파일이 아니라 페이지 안 SVG — 일본 수집 환경에 그림 도구가 없고, 그림 속 글자를 게이트가 그대로 본다.
# 금리와 등락 폭은 표와 같은 _num, _cd로 표시한다.
JGBC_CSS = ('\n.jgbc { margin: 14px 0 4px; max-width: 680px; }\n'
            '.jgbc svg { display: block; width: 100%; height: auto; }\n')
# 좁은 그림(420) 하나를 넓혀 쓴다 — 휴대폰(≈350px)에서 글자가 0.83배, 데스크톱(680px 상한)에서 1.6배(미국 PNG 와 비슷)
JGBC_W, JGBC_H = 420, 262
_JGBC_BLUE, _JGBC_AMBER, _JGBC_INK, _JGBC_MUTED, _JGBC_GRID = '#0064FF', '#D97706', '#191F28', '#8B95A1', '#F2F4F6'


def jgbcurve_points(d):
    """-> (오늘 [(만기, 값, 글자)], 1주 전 [(만기, 값, bp 글자)] | None, 1주 전 날짜 | None, 빠진 만기).
    전주 비교값이 없는 구판은 표의 5거래일 전 값으로 기존 그림을 재현한다."""
    jgb = d.get('jgb') or {}
    today = [(t, jgb[t]['value'], _num(jgb[t]['value'], 3, '%')) for t in RT.TENORS
             if isinstance(jgb.get(t), dict) and jgb[t].get('value') is not None]
    gone = [t for t in RT.TENORS if t not in {x[0] for x in today}]
    if 'jgb_week' in d:
        ref = d['jgb_week']
        changes = B.week_changes(d, [t for t, _, _ in today])
        if not changes:
            return today, None, None, gone
        week = [(t, ref['points'][t], _cd(*changes[t], 'bp', 1, color=False)) for t, _, _ in today]
        return today, week, ref['date'], gone
    week, dates = [], set()
    for t, _, _ in today:
        it = B.get(d, f'b.jgb.{t}.chg5')
        ends = (it or {}).get('ends') or []
        if not it or not ends or ends[0].get('value') is None:
            week = None
            break
        dates.add(ends[0]['date'])
        week.append((t, ends[0]['value'], _b_cell(d, f'b.jgb.{t}.chg5', 'bp', 1, invert=True, color=False)))
    if week is not None and len(dates) != 1:
        week = None
    return today, week, (dates.pop() if week else None), gone


def _tick(span):
    for step in (0.05, 0.1, 0.2, 0.25, 0.5, 1.0):
        if span / step <= 6:
            return step
    return 1.0


def _curve_rows(xs, today, week, t_day, wdate):
    """곡선의 기울기와 관계없이 각 만기 바로 아래에 두 금리와 등락 폭을 맞춘다."""
    rows = [(t_day[5:].replace('-', '/'), _JGBC_BLUE, [text for _, _, text in today]),
            (wdate[5:].replace('-', '/'), '#A45106', [_num(v, 3, '%') for _, v, _ in week]),
            ('변동', '#4E5968', [text for _, _, text in week])]
    parts = []
    for i, (label, color, values) in enumerate(rows):
        y = JGBC_H + 9 + 17 * i
        parts.append(f'<text x="4" y="{y}" font-size="10" font-weight="600" fill="{color}">{label}</text>')
        for x, text in zip(xs, values):
            parts.append(f'<text x="{x:.1f}" y="{y}" text-anchor="middle" font-size="10.5" '
                         f'font-weight="600" fill="{color}">{text}</text>')
    return ''.join(parts)


def _t_jgbcurve(d):
    today, week, wdate, gone = jgbcurve_points(d)
    if len(today) < 4:
        return ''
    vals = [v for _, v, _ in today] + ([v for _, v, _ in week] if week else [])
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.14, 0.05)
    lo, hi = lo - pad, hi + pad * 1.4             # 위쪽은 금리 글자 자리
    left, right, top, bottom = 44, JGBC_W - 30, 40, JGBC_H - 30
    first = left + 18                             # 첫 점 아래 bp 글자가 눈금 글자와 겹치지 않게
    step = (right - first) / (len(today) - 1)
    xs = [first + i * step for i in range(len(today))]

    def y(v):
        return bottom - (v - lo) / (hi - lo) * (bottom - top)

    parts = []
    tick = _tick(hi - lo)
    g = (int(lo / tick) + 1) * tick
    while g < hi:
        parts.append(f'<line x1="{left}" y1="{y(g):.1f}" x2="{JGBC_W - 8}" y2="{y(g):.1f}" stroke="{_JGBC_GRID}"/>'
                     f'<text x="{left - 6}" y="{y(g) + 3.5:.1f}" text-anchor="end" font-size="9.5" '
                     f'fill="{_JGBC_MUTED}">{g:.2f}%</text>')
        g += tick
    for x, (t, _, _) in zip(xs, today):
        parts.append(f'<text x="{x:.1f}" y="{JGBC_H - 10}" text-anchor="middle" font-size="11" font-weight="600" '
                     f'fill="#4E5968">{t[:-1]}년</text>')
    if week:
        pts = ' '.join(f'{x:.1f},{y(v):.1f}' for x, (_, v, _) in zip(xs, week))
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{_JGBC_AMBER}" stroke-width="1.6" '
                     f'stroke-dasharray="5 3"/>')
        for x, (_, v, _) in zip(xs, week):
            parts.append(f'<circle cx="{x:.1f}" cy="{y(v):.1f}" r="3" fill="#fff" stroke="{_JGBC_AMBER}" '
                         f'stroke-width="1.6"/>')
    pts = ' '.join(f'{x:.1f},{y(v):.1f}' for x, (_, v, _) in zip(xs, today))
    parts.append(f'<polyline points="{pts}" fill="none" stroke="{_JGBC_BLUE}" stroke-width="2.2"/>')
    calendar_week = 'jgb_week' in d and bool(week)
    for i, (x, (_, v, text)) in enumerate(zip(xs, today)):
        parts.append(f'<circle cx="{x:.1f}" cy="{y(v):.1f}" r="3.8" fill="{_JGBC_BLUE}" stroke="#fff" stroke-width="1.5"/>')
        if calendar_week:
            continue
        parts.append(f'<text x="{x:.1f}" y="{y(v) - 9:.1f}" text-anchor="middle" font-size="11" font-weight="700" '
                     f'fill="{_JGBC_INK}">{text}</text>')
        if week:
            low = max(y(v), y(week[i][1]))
            parts.append(f'<text x="{x:.1f}" y="{low + 16:.1f}" text-anchor="middle" font-size="9.5" '
                         f'fill="{_JGBC_MUTED}">{week[i][2]}</text>')
    t_day = (d.get('jgb') or {})[today[0][0]]['period']
    parts.append(f'<line x1="{left}" y1="12" x2="{left + 18}" y2="12" stroke="{_JGBC_BLUE}" stroke-width="2.2"/>'
                 f'<text x="{left + 23}" y="15.5" font-size="10.5" font-weight="700" fill="#4E5968">{_md(t_day)}</text>')
    if week:
        basis = '전주' if calendar_week else '5거래일 전'
        parts.append(f'<line x1="{left + 90}" y1="12" x2="{left + 108}" y2="12" stroke="{_JGBC_AMBER}" '
                     f'stroke-width="1.6" stroke-dasharray="5 3"/><text x="{left + 113}" y="15.5" font-size="10.5" '
                     f'fill="{_JGBC_MUTED}">{_md(wdate)}({basis})</text>')
    label = '일본 국채 금리 곡선' + (f' — {_md(t_day)}과 1주 전 {_md(wdate)}' if week else f' — {_md(t_day)}')
    height = JGBC_H
    if calendar_week:
        parts.append(_curve_rows(xs, today, week, t_day, wdate))
        height += 54
        label = f'일본 국채 금리 곡선 — {_md(t_day)}, 전주 {_md(wdate)}'
    svg = (f'<svg viewBox="0 0 {JGBC_W} {height}" role="img" aria-label="{_e(label)}" '
           f'font-family="Pretendard, \'Apple SD Gothic Neo\', sans-serif">' + ''.join(parts) + '</svg>')
    return f'<div class="jgbc">{svg}</div><p class="caption">{jgbcurve_caption(d, today, week, wdate, gone)}</p>'


def jgbcurve_caption(d, today, week, wdate, gone):
    t_day = (d.get('jgb') or {})[today[0][0]]['period']
    src = jgb_source(d)
    if src == 'naver':
        cap = f'금리 곡선 — 네이버증권 지표물 도쿄 마감 호가, 실선은 {day_ko(t_day)}'
    else:
        cap = f'금리 곡선 — 재무성 커브, 실선은 {day_ko(t_day)} 값(오늘 값이 아니다)'
    if 'jgb_week' in d:
        if week:
            cap += f', 점선은 전주 {day_ko(wdate)}. 맨 아래 줄은 전주 대비 금리 변동 폭(bp)이다.'
        elif (d.get('fetch_status') or {}).get('jgb_week'):
            cap += '. 전주 금리 자료 조회 오류로 비교선을 생략했다.'
        else:
            cap += '. 같은 출처에서 전주 금리를 만기별로 모두 확인하지 못해 비교선을 생략했다.'
    elif week:
        cap += f', 점선은 5거래일 전 {day_ko(wdate)}. 점 아래 숫자는 5거래일 변화(bp).'
    else:
        cap += '. 1주 전과 비교할 수 있는 값이 없어 오늘 곡선만 그렸다.'
    if gone:
        cap += f' {"·".join(f"{t[:-1]}년" for t in gone)}은 확인하지 못해 그리지 않았다.'
    return cap


# ── 닛케이를 움직인 업종·종목(2026-12-02) — `daily_contrib.is_on` 인 스냅샷에서만 ──────────────────────
def _yen(v):
    return _cd(abs(v), 1 if v > 0 else -1 if v < 0 else 0, '엔', 1)


def contrib_caption(c):
    return (f'닛케이 기여 = 직전 세션 닛케이 지수 × 그 종목의 공식 비중(일본경제신문사, {day_ko(c["weights_date"])} 종가 기준) '
            f'× 그날 등락률. 종가는 도쿄 15:30 마감가, 업종은 TOPIX-17 분류(일본거래소그룹). '
            f'기여 합계 {c["sum"]:,.2f}엔 · 공식 등락 {c["index_change"]:,.2f}엔.')


def _t_contrib(d):
    c = d['contrib']
    secs = c['sectors']
    up = [b for b in secs if b['contrib'] > 0][:CB.TABLE_SECTORS]
    down = [b for b in reversed(secs) if b['contrib'] < 0][:CB.TABLE_SECTORS]
    srows = [[_e(CB.sector_name(b['sector17'])), str(b['n']), _yen(b['contrib'])] for b in up + down]
    st = c['stocks']
    top = [s for s in st if s['contrib'] > 0][:CB.TABLE_STOCKS]
    bot = [s for s in reversed(st) if s['contrib'] < 0][:CB.TABLE_STOCKS]
    rows = [[_e(CB.display_name(s)), _e(CB.sector_name(s['sector17'])),
             _cd(abs(s['chg_pct']), 1 if s['chg_pct'] > 0 else -1 if s['chg_pct'] < 0 else 0, '%', 2), _yen(s['contrib'])]
            for s in top + bot]
    return (_table(['업종', '종목 수', '닛케이 기여'], srows, '업종별 합계 — 오른 쪽 상위 3개와 내린 쪽 상위 3개.')
            + _table(['종목', '업종', '등락률', '닛케이 기여'], rows, contrib_caption(c)))


# ── 업종 기간별 수익률 막대(2026-12-02) — `daily_perf.has_perf` 인 스냅샷에서만. 미국 일간 막대와 같은 모양 ──────
PERF_CSS = ('\n.spf-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 14px 0 6px; }\n'
            '.spf-block { background: #fff; border: 1px solid #F2F4F6; border-radius: 14px; padding: 13px 16px;'
            ' break-inside: avoid; page-break-inside: avoid; min-width: 0; }\n'
            '.spf-title { font-size: 13.5px; font-weight: 800; color: #0050D9; letter-spacing: 0.03em; margin: 0 0 8px; }\n'
            '.spf-row { display: flex; align-items: center; gap: 7px; margin-bottom: 4px; }\n'
            '.spf-name { flex: 0 0 116px; font-size: 12.5px; font-weight: 600; color: #4E5968; text-align: right;'
            ' white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }\n'
            '.spf-track { flex: 1 1 auto; height: 13px; min-width: 0; }\n'
            '.spf-bar { height: 13px; border-radius: 4px; min-width: 2px; }\n'
            '.spf-bar.p { background: #00A85A; } .spf-bar.n { background: #FF4040; }\n'
            '.spf-val { flex: 0 0 58px; font-size: 12.5px; font-weight: 700; white-space: nowrap; }\n'
            '.spf-val.p { color: #00A85A; } .spf-val.n { color: #FF4040; } .spf-val.z { color: #8B95A1; }\n'
            '@media (max-width: 560px) { .spf-grid { grid-template-columns: 1fr; }'
            ' .spf-name { flex-basis: 96px; font-size: 12px; } }\n')


def _md(iso):
    d = date.fromisoformat(iso)
    return f'{d.month}월 {d.day}일'


def perf_caption(d):
    items = FX.items(d)
    shown = PF.blocks(d)
    anchors = []
    for h, label, _ in shown:
        e = (items.get(f'p.sector.{IX.SECTOR_KEYS[0]}.{h}') or {}).get('ends') or []
        if e:
            a = e[0]['date']
            anchors.append(f'{label} {_md(a) if a[:4] == d["session"][:4] else f"{a[:4]}년 {_md(a)}"}')
    cap = (f'TOPIX-17 업종지수(일본거래소그룹 공표 종가) 기준, {day_ko(d["session"])} 마감 · 각 기간 기준일 종가 대비 '
           f'등락률(기준일 {", ".join(anchors)}).')
    if 'kabutore' in PF.sources(d):
        cap += (' 우리 기록이 닿지 않는 기준일 값은 가부트레(kabutore.biz) 공개 시계열에서 가져오되, 일본거래소그룹 '
                '공표 종가와 겹치는 날을 모두 대조해 같을 때만 쓴다.')
    missing = [label for h, _, label in PF.HORIZONS if h not in {b[0] for b in shown}]
    if missing:
        cap += f' {"·".join(missing)} 막대는 기준 값을 확인하지 못해 싣지 않았다.'
    return cap


def _t_perf(d):
    shown = PF.blocks(d)
    if not shown:
        return ''
    out = []
    for _, label, rows in shown:
        # 높은 값부터 — 부호는 반올림 전 방향(`direction`)을 따른다(−0.00 도 내린 것)
        vals = sorted(rows, key=lambda r: abs(r[1]) if (r[2] or 0) > 0 else -abs(r[1]), reverse=True)
        top = max(abs(v) for _, v, _ in vals) or 1
        lines = []
        for key, v, direction in vals:
            cls = 'p' if direction and direction > 0 else 'n' if direction and direction < 0 else 'z'
            mark = '+' if cls == 'p' else '-' if cls == 'n' else ''
            w = max(round(abs(v) / top * 100), 1)
            bar = '' if cls == 'z' else f'<div class="spf-bar {cls}" style="width:{w}%"></div>'
            lines.append(f'<div class="spf-row"><span class="spf-name">{_e(IX.SECTOR_NAMES[key])}</span>'
                         f'<div class="spf-track">{bar}</div><span class="spf-val {cls}">{mark}{abs(v):.2f}%</span></div>')
        out.append(f'<div class="spf-block"><div class="spf-title">{label} 수익률</div>' + ''.join(lines) + '</div>')
    return '<div class="spf-grid">' + ''.join(out) + f'</div><p class="caption">{perf_caption(d)}</p>'


# ── B(평소와의 차이) 열 — `daily_b.has_b` 인 스냅샷에서만. 값은 수집기가 `facts` 에 고정한 것만 읽는다 ──────
B_IDX_CAPTION = (' 거래일 열은 휴장일을 뺀 N거래일 전 종가 대비 등락률, 평소 대비는 그날 등락폭을 직전 20거래일 '
                 '평균 등락폭으로 나눈 배수. 계산할 종가가 없는 칸은 「—」.')
B_SEC_CAPTION = ' TOPIX 대비는 업종의 N거래일 등락률에서 TOPIX 의 같은 기간 등락률을 뺀 값(%p). 업종 종가는 11월 19일부터 쌓았다.'
B_JGB_CAPTION = ' N거래일 변화는 네이버증권 지표물 같은 정의끼리의 차(bp). 끝점 값이 없으면 「—」.'


def _b_cell(d, fid, unit, digits, invert=False, color=True):
    it = B.get(d, fid)
    return _cd(it['value'], it.get('direction'), unit, digits, invert=invert, color=color) if it else '—'


def _b_usual(d, fid):
    it = B.get(d, fid)
    return f'{it["value"]:.1f}배' if it else '—'


def _missing_caption(names, ahead=False):
    # 오늘·앞날 캡션은 글자가 달라야 한다 — 게이트가 코드 표 조각마다 「정확히 한 번」 을 센다
    head = '앞으로 2주 발표 일정표 미확인 계열' if ahead else '발표 일정표 미확인 계열'
    return f'{head}: {"·".join(names)}.' if names else ''


def _join(*parts):
    return ' '.join(p for p in parts if p)


def board_period(p):
    """표 판 기간 — 월간 '2026-10' → '10월', 분기(단칸) '2026Q4' → '12월 조사'."""
    m = re.fullmatch(r'(\d{4})Q([1-4])', p or '')
    return f'{int(m.group(2)) * 3}월 조사' if m else day_ko(p)


def _bv(v, unit):
    if v is None:
        return '—'
    return f'{v:.1f}%' if unit == '%' else f'{v:d}'


def _t_board(d, miss):
    """매크로 지표 표(2026-12-04) — 발표가 없는 날에도 10줄. 묶음(물가·고용…)은 머리 줄, 오늘 발표 줄은 발표일 칸에 「오늘」."""
    head = ['지표', '기간', '값', '직전', '3개월 평균(앞→최근)', '발표일']
    body, last = [], None
    for r in d['macro_board']:
        if r['group'] != last:
            body.append(f'<tr class="grp"><td colspan="{len(head)}"><strong>{_e(r["group"])}</strong></td></tr>')
            last = r['group']
        if r['status'] == 'failed':
            cells = [_e(r['name_ko']), '—', '확인 못 함', '—', '—', '—']
        else:
            val = _bv(r['value'], r['unit']) + (' (오늘 발표분 미반영)' if r['status'] == 'pending' else '')
            trend = ('—' if r['avg_recent'] is None
                     else f'{_bv(r["avg_prior"], r["unit"])} → {_bv(r["avg_recent"], r["unit"])}')
            when = '오늘' if r['today'] else (day_ko(r['released_on']) if r['released_on'] else '—')
            cells = [_e(r['name_ko']), _e(board_period(r['period'])), val, _bv(r['prev_value'], r['unit']), trend, when]
        body.append('<tr>' + ''.join(f'<td>{c}</td>' for c in cells) + '</tr>')
    today = (d.get('calendar') or {}).get('today') or []
    other = [e['name_ko'] for e in today
             if (e.get('kind') == 'meeting' or (e.get('kind') == 'release' and e.get('series') not in MB.EXPAND))]
    note = _join('물가·돈은 전년 대비, 실업률은 계절조정, 광공업생산은 계절조정 지수의 전월 대비, 단칸은 업황이 '
                 '「좋다」−「나쁘다」 응답 비율(%포인트). 시장 예상치는 싣지 않는다.',
                 ('오늘 표 밖 일정: ' + '·'.join(_e(n) for n in other) + '.') if other else '',
                 _missing_caption(miss))
    th = ''.join(f'<th>{_e(h)}</th>' for h in head)
    return (f'<div class="tbl-scroll"><table><thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
            f'<p class="caption">{note}</p>')


def _t_macro_v2(d):
    """부재는 코드 캡션만 말한다(§7): 그날 행이 0 이고 미확인 계열이 없을 때만 「없다」."""
    cal = d.get('calendar') or {}
    miss = (cal.get('coverage') or {}).get('today_missing')
    miss = list(CAL.REQUIRED_NAMES.values()) if miss is None else miss
    if MB.has_board(d):                # 표 판(2026-12-04~) — 옛 판은 아래 그대로(바이트 같음)
        return _t_board(d, miss)
    if d.get('macro'):
        table = _t_macro(d)            # 행이 있으면 옛 표 그대로 — 캡션 끝에 미확인 계열만 덧붙인다
        head, sep, cap = table.rpartition('<p class="caption">')
        return head + sep + _join(cap[:-len('</p>')], _missing_caption(miss)) + '</p>'
    today = cal.get('today') or []
    meetings = [e for e in today if e.get('kind') == 'meeting']
    if any(e.get('kind') == 'release' for e in today):
        text = _join('오늘 일정표에 잡힌 발표를 이 표에 싣지 못했다.', _missing_caption(miss))
    elif meetings:
        text = _join('오늘 일정표에는 회의 일정만 있다: ' + '·'.join(_e(e['name_ko']) for e in meetings) + '.',
                     _missing_caption(miss))
    elif miss:
        text = _missing_caption(miss)
    else:
        text = f'확인해 둔 발표 일정표(필수 {len(CAL.REQUIRED)}개 계열)에 오늘 잡힌 일본 지표가 없다.'
    return f'<p class="caption">{text}</p>'


def _t_next_v2(d):
    cal = d.get('calendar') or {}
    miss = (cal.get('coverage') or {}).get('upcoming_missing')
    miss = list(CAL.REQUIRED_NAMES.values()) if miss is None else miss
    rows = [[_e(day_ko(e['date'])), _e(e.get('time_jst') or '—'), _e(e['name_ko'])] for e in cal.get('upcoming') or []]
    if rows:
        return _table(['날짜', '시각(JST)', '일정'], rows, _join('원출처 공표 일정 기준.', _missing_caption(miss, True)))
    if miss:
        return f'<p class="caption">{_missing_caption(miss, True)}</p>'
    return (f'<p class="caption">확인해 둔 발표 일정표(필수 {len(CAL.REQUIRED)}개 계열)에는 앞으로 2주 안에 잡힌 '
            '일본 지표가 없다.</p>')


# ── 구조(2판) — 생성 요소를 넣는 자리를 조립기가 통제한다(11·12회차) ─────────────────────────
GEN_PLACEHOLDERS = {'equity': ('topix', 'sectors'), 'bonds': ('curve',)}
B_GEN_PLACEHOLDERS = {'equity': ('usual',)}      # B 가 있는 스냅샷만(`daily_b.has_b`) — 옛 글의 요구는 그대로
C_PLACEHOLDERS = {'equity': ('contrib',)}        # 기여도 날만(`daily_contrib.is_on`) — 코드 표 자리
C_GEN_PLACEHOLDERS = {'equity': ('contrib',)}    # 기여도 날만 — 생성 문장 자리
P_PLACEHOLDERS = {'equity': ('perf',)}           # 업종 기간 막대가 있는 스냅샷만(`daily_perf.has_perf`)
J_PLACEHOLDERS = {'bonds': ('jgbcurve',)}       # 여섯 만기 판만(`daily_rates.has_six`) — 금리 곡선 그림 자리
_TOKEN = re.compile(r'<!--.*?-->|<(/?)([a-zA-Z][\w-]*)((?:"[^"]*"|\'[^\']*\'|[^>"\'])*)>', re.S)
_RAW = re.compile(r'(?is)<(script|style)\b')


def section_tag_re(name):
    """생성 요소·코드 표의 부모로 허용하는 절 여는 태그. 조립(`assemble`)과 조판이 붙이는 `id="read-N"` 만 허용.
    `comment` 는 조립이 붙인 연구 원장 cycle 표식(`data-research-cycle`, 2026-12-04)도 받는다."""
    cyc = r'(?: data-research-cycle="' + CYCLE_ID + '")?' if name == 'comment' else ''
    return re.compile(r'<section(?: id="read-\d+")? class="card" data-section="' + re.escape(name)
                      + '"' + cyc + r'(?: id="read-\d+")?>')


# 원장 cycle id 의 글자 — 조립이 여는 태그에 그대로 싣는다. 이 꼴이 아니면 조립하지 않는다(멈추고 알린다).
CYCLE_ID = r'[A-Za-z0-9][A-Za-z0-9._:-]*'



def walk(html):
    """(종류, 이름, 시작, 끝, 부모 여는 태그들) — 종류: open/close/comment/text. script·style 안의 글은 건너뛴다.
    주석은 `<!--` 부터 처음 나오는 `-->` 까지 한 토큰이다 — 그 안의 태그·자리표시자는 원소가 아니다."""
    stack, pos = [], 0
    while True:
        m = _TOKEN.search(html, pos)
        if not m:
            break
        if m.start() > pos and html[pos:m.start()].strip():
            yield 'text', None, pos, m.start(), tuple(stack)
        pos = m.end()
        tok = m.group(0)
        if tok.startswith('<!--'):
            yield 'comment', None, m.start(), m.end(), tuple(stack)
            continue
        closing, name = m.group(1), m.group(2).lower()
        if closing:
            idx = next((i for i in range(len(stack) - 1, -1, -1) if stack[i][0] == name), None)
            if idx is not None:
                del stack[idx:]
            yield 'close', name, m.start(), m.end(), tuple(stack)
            continue
        yield 'open', name, m.start(), m.end(), tuple(stack)
        if name in ('script', 'style'):
            end = re.compile(rf'(?i)</{name}\s*>').search(html, pos)
            pos = end.start() if end else len(html)
            continue
        # 브라우저와 같은 규칙: `/>` 는 빈 요소(VOID)에만 뜻이 있다. `<details/>` 는 닫히지 않은 <details> 다
        # (codex 구현 검토 1회 #5 — `/>` 를 닫힘으로 읽으면 뒤의 생성 문장이 절의 바로 아래로 판정됐다)
        if name not in VOID:
            stack.append((name, tok))
    if html[pos:].strip():
        yield 'text', None, pos, len(html), tuple(stack)


def open_tokens(html):
    """{실제 여는 태그의 시작 위치: 부모 여는 태그 글자 | None}. 주석·script 안의 「태그」는 들지 않는다."""
    return {start: (stack[-1][1] if stack else None) for kind, _, start, _, stack in walk(html) if kind == 'open'}


def validate_v2(body, b=False, c=False, p=False, j=False):
    """2판 본문의 구조 — 자리표시자는 그 절 <section> 의 바로 아래 자식, 맨 바깥은 <section> 만,
    숨기는 속성·style·script·data-gen 금지(11회차 (b)2·12회차). 오류 목록."""
    errs = []
    if re.search(r'data-gen', body, re.I):
        errs.append('본문에 data-gen 이 있다 — 생성 문장은 조립이 넣는다(<!--G:이름--> 자리만 둔다)')
    if _RAW.search(body):
        errs.append('본문에 <style>·<script> 가 있다')
    for m in _TOKEN.finditer(body):
        if m.group(0).startswith('<!--') or m.group(1):
            continue
        attrs = m.group(3)
        if re.search(r'(?i)(?:^|\s)hidden\b', attrs):
            errs.append(f'본문의 <{m.group(2)}> 에 hidden 속성이 있다 — 독자에게 안 보이는 글은 쓰지 않는다')
        if re.search(r'(?i)\bstyle\s*=', attrs):
            errs.append(f'본문의 <{m.group(2)}> 에 style= 가 있다 — 모양은 조립과 조판이 정한다')
    for kind, name, start, end, stack in walk(body):
        if stack:
            continue
        if kind == 'text':
            errs.append(f'절 밖 맨 바깥에 글이 있다: 「{_plain_text(body[start:end])[:30]}」')
        elif kind == 'open' and name != 'section':
            errs.append(f'본문의 맨 바깥에 <{name}> 가 있다 — 머리 카드와 절 <section> 만 나열한다')
    wanted = {}
    for sec, names in GEN_PLACEHOLDERS.items():
        for n in names + (B_GEN_PLACEHOLDERS.get(sec, ()) if b else ()) + (C_GEN_PLACEHOLDERS.get(sec, ()) if c else ()):
            wanted[f'<!--G:{n}-->'] = sec
    for tag in sorted(set(re.findall(r'<!--G:[^>]*?-->', body)) - set(wanted)):
        errs.append(f'{tag} 는 오늘 쓸 수 없는 생성 문장 자리다 — 진단의 「생성 문장」 줄에 나온 것만 둔다')
    for sec, names in table_placeholders(c, p, j).items():
        for n in names:
            wanted[f'<!--T:{n}-->'] = sec
    comments = [(body[a:b], stack) for kind, _, a, b, stack in walk(body) if kind == 'comment']
    for tag, sec in wanted.items():
        n = body.count(tag)
        if n != 1:
            errs.append(f'{tag} 가 {n}번 있다 — 한 번, {sec} 절 바로 아래에 둔다')
            continue
        own = [stack for text, stack in comments if text == tag]
        if len(own) != 1:
            errs.append(f'{tag} 가 다른 주석 안에 있다 — 주석 하나로 그대로 둔다(독자에게 안 보이게 된다)')
            continue
        parent, depth = (own[0][-1][1] if own[0] else None), len(own[0])
        if depth != 1 or not parent or not section_tag_re(sec).fullmatch(parent):
            errs.append(f'{tag} 는 <section class="card" data-section="{sec}"> 의 바로 아래 자식이어야 한다'
                        f'(지금 부모 {parent or "없음"})')
    return list(dict.fromkeys(errs))


def table_placeholders(c=False, p=False, j=False):
    """그날 본문에 둘 코드 표 자리 — 기여도 날이면 주식 절에 `contrib`, 막대가 있는 날이면 `perf`,
    여섯 만기 판이면 채권 절에 `jgbcurve` 가 더해진다."""
    if not c and not p and not j:
        return PLACEHOLDERS
    out = dict(PLACEHOLDERS)
    for extra in (((C_PLACEHOLDERS,) if c else ()) + ((P_PLACEHOLDERS,) if p else ())
                  + ((J_PLACEHOLDERS,) if j else ())):
        for sec, names in extra.items():
            out[sec] = out.get(sec, ()) + names
    return out


def _plain_text(fragment):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', fragment)).strip()


def validate_body(body, want, schema=None, b=False, c=False, p=False, j=False):
    errs = []
    low = body.lower()
    for tag in ('<!doctype', '<html', '<head', '<body'):
        if tag in low:
            errs.append(f'본문에 {tag}> 가 있다 — 문서 껍데기는 조립이 만든다')
    if len(re.findall(r'<h1\b', body)) != 1:
        errs.append('<h1> 은 머리 카드에 하나만 둔다')
    if re.search(r'<table\b', body, re.I):
        errs.append('본문에 표(<table>)가 있다 — 표는 조립이 스냅샷으로 만든다')
    found = _SEC.findall(body)
    names = [n for n, _ in found]
    for s in SECTIONS:
        if names.count(s) != 1:
            errs.append(f'data-section="{s}" 절이 {names.count(s)}번 있다 — 한 번')
    if [n for n in names if n in SECTIONS or n == 'boj'] != list(want):
        errs.append(f'절 순서가 다르다: {" → ".join(names)} (기대 {" → ".join(want)})')
    if names.count('views') > 1:
        errs.append(f'data-section="views" 절이 {names.count("views")}번 있다 — 실을 메모가 있는 날만 한 번')
    elif 'views' in names:
        i = names.index('views')
        if i == 0 or names[i - 1] != 'news':
            errs.append('data-section="views"(증권사 견해·시장 의견) 절은 일본 경제 뉴스 절 바로 뒤에 둔다')
        if not all('data-tg-section' in m.group(0) for m in _VIEWS_OPEN.finditer(body)):
            errs.append('data-section="views" 절에 data-tg-section 표식이 없다 — '
                        '<section class="card" data-section="views" data-tg-section>')
    inner = dict(found)
    for sec, phs in table_placeholders(c, p, j).items():
        for ph in phs:
            tag = f'<!--T:{ph}-->'
            n = body.count(tag)
            if n != 1:
                errs.append(f'{tag} 가 {n}번 있다 — 한 번, {sec} 절 안에 둔다')
            elif sec in inner and tag not in inner[sec]:
                errs.append(f'{tag} 가 {sec} 절 밖에 있다')
    if schema == FX.SCHEMA:
        errs += [e for e in validate_v2(body, b=b, c=c, p=p, j=j) if e not in errs]
        errs += [e for e in _v2_section_opens(body) if e not in errs]
    return errs


# 2판의 절 여는 태그는 이름 하나만 작성자 몫이다 — 번호(id)는 조립이 매기고, 다른 속성(따옴표 속 `>` 포함)은
# 받지 않는다(2026-11-21 시험 운행: 직전 발행본을 본뜬 id 가 조립의 id 와 겹쳐 생성 요소 부모 검사가 실패했다).
# 검사(`validate_body`)와 조립(`assemble`)이 같은 두 정규식을 쓴다 — 조립은 `_SEC` 으로 태그 끝을 따로 찾지 않는다.
_ANY_SEC_OPEN = re.compile(r'<section\b(?:"[^"]*"|\'[^\']*\'|[^>"\'])*>', re.I)
_PLAIN_OPEN = re.compile(r'<section(?: id="read-\d+")? class="card" data-section="([a-z]+)"'
                         r'( data-tg-section)?(?: id="read-\d+")?>')
_DS_WORD = re.compile(r'data-section', re.I)


def _plain_open(tag):
    """정해진 꼴이면 절 이름, 아니면 None."""
    p = _PLAIN_OPEN.fullmatch(tag)
    return p.group(1) if p and bool(p.group(2)) == (p.group(1) == 'views') else None


def _v2_section_opens(body):
    errs, ok = [], 0
    for m in _ANY_SEC_OPEN.finditer(body):
        tag = m.group(0)
        if not _DS_WORD.search(tag):
            continue
        if _plain_open(tag) is None:
            errs.append(f'절 여는 태그는 <section class="card" data-section="이름"> 꼴만 쓴다'
                        f'(견해 절만 data-tg-section 을 붙인다): {tag[:80]}')
        else:
            ok += 1
    # 따옴표가 안 닫혀 위 훑기에 안 잡힌 태그·다른 요소에 붙인 data-section 까지 — 이 글자는 절 여는 태그에만 온다.
    stray = len(_DS_WORD.findall(body)) - ok - len(errs)
    if stray > 0:
        errs.append(f'data-section 글자가 절 여는 태그 밖에 {stray}번 있다 — 절 여는 태그에만 쓴다')
    return errs


def _v2_number_sections(body, cycle=None):
    """2판 조립: 절 여는 태그를 정해진 꼴로 다시 쓰며 번호를 매긴다. 꼴이 다르면 조립하지 않는다 —
    `validate_body` 를 거치지 않은 호출에서도 태그 꼬리가 본문 글자로 남지 않는다(codex 수정 검토 2회 #5).
    `cycle` = 그 세션의 연구 원장 cycle id(「시장 판단 및 전략」 글, 2026-12-04) — `comment` 여는 태그에만 단다.
    작성자 본문의 태그 꼴은 그대로다(작성자는 이 속성을 쓰지 않는다)."""
    errs = _v2_section_opens(body)
    if errs:
        raise ValueError('; '.join(errs))
    if cycle is not None and not re.fullmatch(CYCLE_ID, cycle):
        raise ValueError(f'원장 cycle id 「{cycle[:60]}」 가 여는 태그에 실을 수 있는 꼴이 아니다')
    n = 0

    def _open(m):
        nonlocal n
        name = _plain_open(m.group(0)) if _DS_WORD.search(m.group(0)) else None
        if name is None:
            return m.group(0)
        n += 1
        tg = ' data-tg-section' if name == 'views' else ''
        if name == 'comment' and cycle is not None:
            tg = f' data-research-cycle="{cycle}"'
        return f'<section id="read-{n}" class="card" data-section="{name}"{tg}>'

    out = _ANY_SEC_OPEN.sub(_open, body)
    if cycle is not None and f'data-research-cycle="{cycle}"' not in out:
        raise ValueError('comment 절이 없어 원장 cycle 표식을 달 곳이 없다')
    return out


def _credits(d):
    if FX.is_v2(d) and MB.has_board(d):
        return (f'닛케이 225 종가는 일본경제신문사, TOPIX·업종지수는 일본거래소그룹(JPX), {JGB_CREDIT[jgb_source(d)]}, '
                '콜금리·기업물가·서비스가격·통화 지표·단칸은 일본은행, 소비자물가·실업률은 총무성, '
                '광공업생산은 경제산업성(e-Stat), 종목·환율은 거래소 체결가(yfinance) 기준이다.')
    if FX.is_v2(d):
        return (f'닛케이 225 종가는 일본경제신문사, TOPIX·업종지수는 일본거래소그룹(JPX), {JGB_CREDIT[jgb_source(d)]}, '
                '콜금리·지표는 일본은행, 종목·환율은 거래소 체결가(yfinance) 기준이다.')
    return (f'닛케이 225 종가는 일본경제신문사, {JGB_CREDIT[jgb_source(d)]}, 콜금리·지표는 일본은행, '
            '업종·종목·환율은 거래소 체결가(yfinance) 기준이다.')


def assemble(body, meta, d, cycle=None):
    """`cycle` = 「시장 판단 및 전략」 글의 원장 cycle id(`build_japan_daily.assemble` 이 사본 원장에서 읽는다).
    None 이면 옛 조립 그대로 — 바이트가 같다."""
    v2 = FX.is_v2(d)
    if cycle is not None and not v2:
        raise ValueError('원장 cycle 표식은 2판 스냅샷에만 단다')
    if v2:
        body = _v2_number_sections(body, cycle)   # 생성 조각을 끼우기 전 — 다시 쓰는 것은 작성자 본문의 태그뿐이다
    for name, frag in render_tables(d).items():
        body = body.replace(f'<!--T:{name}-->', frag)
    if v2:
        for name, frag in FX.generated(d).items():
            body = body.replace(f'<!--G:{name}-->', frag)
    n = 0

    def _id(m):
        nonlocal n
        n += 1
        return m.group(0).replace('<section', f'<section id="read-{n}"', 1)

    if not v2:
        body = _SEC.sub(_id, body)
    s = d['session']
    # 일본은행 절이 있는 날만 인용 카드 조판을 더한다 — 없는 날의 조립본은 바이트 그대로(옛 판 재연 시험)
    cb_css = CB_CSS if re.search(r'data-section="boj"', body) else ''
    # 막대가 실린 날만 막대 조판을 더한다 — 없는 날(옛 글·실을 기간 없음)의 조립본은 바이트 그대로
    if v2 and PF.has_perf(d) and render_tables(d).get('perf'):
        cb_css += PERF_CSS
    if v2 and RT.has_six(d) and render_tables(d).get('jgbcurve'):
        cb_css += JGBC_CSS
    url = f'https://fdo2a.github.io/japan/daily/{s}.html'
    title, summary = S.escape(meta['title'].strip()), S.escape(meta['summary'].strip())
    wd = S.WEEKDAYS[date.fromisoformat(s).weekday()]
    back = S.crumbs([('일본 시장', '../index.html'), ('일간', None)])
    return (
        '<!DOCTYPE html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{title}</title>\n<meta name="description" content="{summary}">\n'
        f'<link rel="canonical" href="{url}">\n<meta property="og:type" content="article">\n'
        f'<meta property="og:title" content="{BRAND} — {s}">\n'
        f'<meta property="og:url" content="{url}">\n<meta property="og:description" content="{summary}">\n'
        f'{S.FONT_LINK}\n<style>\n{S.css("us")}{signcolor.CSS}{cb_css}\n</style>\n{S.ANALYTICS}\n</head>\n'
        '<body data-layout="prose" data-register="da">\n'
        f'<div class="topbar"><span class="brand">{BRAND}</span>'
        f'<span class="date">일본 시장 마감 · {day_ko(s)}({wd})</span></div>\n{back}\n'
        f'<div class="container">\n{body}\n'
        f'<footer class="disclaimer"><p>{_credits(d)} 투자 판단의 참고 자료이며 투자 권유가 아니다.</p>'
        f'<p lang="en">{_e(BOJ_CREDIT)}</p></footer>\n'
        '</div>\n</body>\n</html>\n')
