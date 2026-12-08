"""매크로 렌즈 — §9 「매크로가 미는 자산 방향과 그 반영 정도」의 숫자 칸(2026-12-03, 묶음 ①).

순수 함수만 둔다(네트워크 없음). 수집은 `scripts/build_macro_lens.py` 가 하고 여기에 원천 행을 넘긴다.
계산 가능한 사실은 코드가 쓴다 — 작성자는 `data/macro_lens.json` 의 값을 `ml:rows.<key>.<field>` 칸으로
옮겨 적고 해석만 한다. 표 조각(`render_tables`)은 작성자가 그대로 끼운다.

지키는 것:
  * 모든 기간 계산은 **달력 열쇠**다. FRED 는 빈 값을 빼고 주므로(2025-10 CPI 미발표) 자리로 12칸
    거슬러 세면 다른 달과 견준다. t 와 정확히 n개월 전이 둘 다 있을 때만 계산한다.
  * 원천 행 날짜 > report_date 인 행은 버린다 — NROU·FEDTARMDLR 은 2036 전망까지 있고(observation_end=9999),
    야후 선물·네이버 일본 국채는 수집 시각(다음 날 아침 KST)에 이미 다음 날 봉이 있다.
  * 값이 null 인 행만 `missing` 에 오른다. 칸 검사(facts._st_ml)는 missing 에 있는 key 를 통째로
    무효로 하므로 prev·chg 만 빈 행을 올리면 멀쩡한 값까지 막힌다.
"""
import calendar as _cal
import datetime as dt
import html as _html
from decimal import ROUND_HALF_UP, Decimal

RINGS = ('inflation', 'labor', 'growth', 'financial', 'fedpath', 'priced')
FREQS = ('daily', 'weekly', 'monthly', 'quarterly', 'irregular')
HEAD = ('지표', '값', '기준 기간', '기준선·차이', '직전', '발표·관측')
PCE_TARGET = 2.0
RSTAR_INFL = 2.0
FF_MIN_POST_DAYS = 7          # 회의 뒤 남은 날이 이보다 적으면 다음 달 월물 평균을 회의 뒤 금리로(CME 방식)
FF_CODES = 'FGHJKMNQUVXZ'
PCTILE_DAYS = 730
PCTILE_MIN_OBS = 250

# key: (label_ko, ring, asset, kind, freq, source_ko)
META = {
    # 물가
    'core_pce_3m': ('근원 PCE 물가 3개월 연율', 'inflation', None, 'pct', 'monthly', 'BEA(FRED)'),
    'core_pce_6m': ('근원 PCE 물가 6개월 연율', 'inflation', None, 'pct', 'monthly', 'BEA(FRED)'),
    'core_pce_yoy': ('근원 PCE 물가 전년비', 'inflation', None, 'pct', 'monthly', 'BEA(FRED)'),
    'supercore_pce_3m': ('슈퍼코어 PCE(주거·에너지 뺀 서비스) 3개월 연율', 'inflation', None, 'pct', 'monthly',
                         'BEA(FRED)'),
    'trimmed_pce_yoy': ('절사평균 PCE 전년비', 'inflation', None, 'pct', 'monthly', '댈러스 연은(FRED)'),
    'median_cpi': ('중앙값 CPI 월간 연율', 'inflation', None, 'pct', 'monthly', '클리블랜드 연은(FRED)'),
    'infl_exp_1y': ('1년 기대인플레이션(클리블랜드 연은 모형)', 'inflation', None, 'pct', 'monthly',
                    '클리블랜드 연은(FRED)'),
    # 고용
    'unrate': ('실업률', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'u_star_cbo': ('CBO 자연실업률', 'labor', None, 'pct', 'quarterly', 'CBO(FRED)'),
    'u6': ('광의 실업률(U6)', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'prime_epop': ('핵심연령 고용률', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'prime_lfpr': ('핵심연령 경제활동참가율', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'vu_ratio': ('구인 ÷ 실업자', 'labor', None, 'ratio', 'monthly', 'BLS(FRED)'),
    'quits_rate': ('자발적 이직률', 'labor', None, 'pct', 'monthly', 'BLS JOLTS(FRED)'),
    'hires_rate': ('채용률', 'labor', None, 'pct', 'monthly', 'BLS JOLTS(FRED)'),
    'layoffs_rate': ('해고율', 'labor', None, 'pct', 'monthly', 'BLS JOLTS(FRED)'),
    'share_pbs': ('고용 증가 중 전문·사업서비스 몫', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'share_health': ('고용 증가 중 보건·사회복지 몫', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'share_lah': ('고용 증가 중 여가·접객 몫', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'share_cons': ('고용 증가 중 건설 몫', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'share_gov': ('고용 증가 중 정부 몫', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'share_mfg': ('고용 증가 중 제조 몫', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'payroll_3m': ('비농업 고용 3개월 증감 합', 'labor', None, 'persons_k', 'monthly', 'BLS(FRED)'),
    'real_ahe_index': ('실질 시간당 임금 지수(명목 임금 ÷ CPI)', 'labor', None, 'index', 'monthly', 'BLS(FRED)'),
    'real_ahe_yoy': ('실질 시간당 임금 전년비', 'labor', None, 'pct', 'monthly', 'BLS(FRED)'),
    'eci_wages_yoy': ('고용비용지수 임금 전년비', 'labor', None, 'pct', 'quarterly', 'BLS(FRED)'),
    # 성장
    'gdpnow': ('GDPNow 성장률 전망(연율)', 'growth', None, 'pct', 'irregular', '애틀랜타 연은(FRED)'),
    'saving_rate': ('개인 저축률', 'growth', None, 'pct', 'monthly', 'BEA(FRED)'),
    'permits': ('건축허가(연율)', 'growth', None, 'k_units', 'monthly', 'Census(FRED)'),
    'mortgage30': ('30년 고정 모기지 금리', 'growth', None, 'pct', 'weekly', '프레디맥(FRED)'),
    'ism_manufacturing': ('ISM 제조업 PMI', 'growth', None, 'index', 'monthly', 'ISM'),
    'ism_services': ('ISM 서비스업 PMI', 'growth', None, 'index', 'monthly', 'ISM'),
    'sp_manufacturing': ('S&P Global 미국 제조업 PMI', 'growth', None, 'index', 'monthly', 'S&P Global'),
    'sp_services': ('S&P Global 미국 서비스업 PMI', 'growth', None, 'index', 'monthly', 'S&P Global'),
    'sp_composite': ('S&P Global 미국 종합 PMI', 'growth', None, 'index', 'monthly', 'S&P Global'),
    'cb_confidence': ('컨퍼런스보드 소비자신뢰지수', 'growth', None, 'index', 'monthly', '컨퍼런스보드'),
    # 금융 여건
    'fed_target_lower': ('정책금리 목표 범위 하단', 'financial', None, 'pct', 'daily', '연준(FRED)'),
    'fed_target_upper': ('정책금리 목표 범위 상단', 'financial', None, 'pct', 'daily', '연준(FRED)'),
    'effr': ('실효 연방기금금리', 'financial', None, 'pct', 'daily', '뉴욕 연은(FRED)'),
    'real_policy_rate': ('실질 정책금리(실효금리 − 1년 기대인플레이션)', 'financial', None, 'pct', 'monthly',
                         '뉴욕 연은·클리블랜드 연은(FRED)'),
    'r_star_sep': ('중립 실질금리(SEP 장기 금리 − 물가 목표)', 'financial', None, 'pct', 'irregular', '연준 SEP(FRED)'),
    'policy_vs_rstar': ('실질 정책금리 − 중립 실질금리', 'financial', None, 'pp', 'monthly', '계산(FRED)'),
    'ccc_oas': ('CCC 등급 하이일드 스프레드', 'financial', None, 'bp', 'daily', 'ICE BofA(FRED)'),
    'sloos_ci_large': ('대·중견기업 대출 기준 강화 순비율', 'financial', None, 'pct', 'quarterly', '연준 SLOOS(FRED)'),
    'sloos_ci_small': ('소기업 대출 기준 강화 순비율', 'financial', None, 'pct', 'quarterly', '연준 SLOOS(FRED)'),
    'sloos_cre': ('상업용 부동산 대출 기준 강화 순비율', 'financial', None, 'pct', 'quarterly', '연준 SLOOS(FRED)'),
    'nfci': ('시카고 연은 금융여건지수', 'financial', None, 'index', 'weekly', '시카고 연은(FRED)'),
    'reserves': ('지급준비금', 'financial', None, 'usd_b', 'weekly', '연준 H.4.1(FRED)'),
    'on_rrp': ('역레포 잔액', 'financial', None, 'usd_b', 'daily', '뉴욕 연은(FRED)'),
    # 연준 경로
    'ff_post_m1': ('다음 회의 뒤 내재 금리', 'fedpath', None, 'pct', 'daily', 'CME 연방기금 선물(야후)'),
    'ff_post_m2': ('그다음 회의 뒤 내재 금리', 'fedpath', None, 'pct', 'daily', 'CME 연방기금 선물(야후)'),
    'ff_gap_m1': ('다음 회의 내재 금리 − 목표 범위 중간', 'fedpath', None, 'bp', 'daily', 'CME 연방기금 선물(야후)'),
    'ff_gap_m2': ('그다음 회의 내재 금리 − 목표 범위 중간', 'fedpath', None, 'bp', 'daily', 'CME 연방기금 선물(야후)'),
    'ff_implied_3m': ('3개월 뒤 월물 내재 평균 금리', 'fedpath', None, 'pct', 'daily', 'CME 연방기금 선물(야후)'),
    'ff_implied_6m': ('6개월 뒤 월물 내재 평균 금리', 'fedpath', None, 'pct', 'daily', 'CME 연방기금 선물(야후)'),
    'ff_gap_3m': ('3개월 뒤 월물 내재 금리 − 목표 범위 중간', 'fedpath', None, 'bp', 'daily', 'CME 연방기금 선물(야후)'),
    'ff_gap_6m': ('6개월 뒤 월물 내재 금리 − 목표 범위 중간', 'fedpath', None, 'bp', 'daily', 'CME 연방기금 선물(야후)'),
    'ust2_minus_effr': ('2년물 − 실효금리', 'fedpath', None, 'bp', 'daily', '16:00 ET 컷·뉴욕 연은(FRED)'),
    # 반영도
    'move': ('MOVE 국채 변동성', 'priced', 'bonds', 'index', 'daily', 'ICE(야후)'),
    'gvz': ('금 변동성(GVZ)', 'priced', 'metals', 'index', 'daily', 'Cboe(야후)'),
    'spread_de_2y': ('미국 − 독일 2년물', 'priced', 'fx', 'bp', 'daily', '16:00 ET 컷·네이버'),
    'spread_gb_2y': ('미국 − 영국 2년물', 'priced', 'fx', 'bp', 'daily', '16:00 ET 컷·네이버'),
    'spread_jp_2y': ('미국 − 일본 2년물', 'priced', 'fx', 'bp', 'daily', '16:00 ET 컷·네이버'),
    'spread_de_10y': ('미국 − 독일 10년물', 'priced', 'fx', 'bp', 'daily', '16:00 ET 컷·네이버'),
    'spread_gb_10y': ('미국 − 영국 10년물', 'priced', 'fx', 'bp', 'daily', '16:00 ET 컷·네이버'),
    'spread_jp_10y': ('미국 − 일본 10년물', 'priced', 'fx', 'bp', 'daily', '16:00 ET 컷·네이버'),
    'vix': ('VIX', 'priced', 'equities', 'index', 'daily', 'Cboe(야후)'),
    'vix3m': ('VIX 3개월', 'priced', 'equities', 'index', 'daily', 'Cboe(야후)'),
    'spy_trailing_pe': ('S&P 500(SPY) 후행 P/E', 'priced', 'equities', 'ratio', 'irregular', '야후'),
    'wti_m1_m6': ('WTI 근월물 − 5개월 뒤 월물', 'priced', 'energy', 'usd', 'daily', 'NYMEX 선물(야후)'),
    'ovx': ('원유 변동성(OVX)', 'priced', 'energy', 'index', 'daily', 'Cboe(야후)'),
}

# 표에 싣는 행(2026-12-04 사용자 「꼭 다 볼 필요는 없는 것들은 글에서 빼. 대신 수집은 해서 레포트를
# 만드는데는 활용하고」). 고리마다 결론을 따라가는 데 필요한 행만 독자에게 보인다. 나머지는 그대로 모아
# `macro_lens.json` 에 남고(`in_table: false`) 작성자가 근거로 읽는다 — `ml:` 칸도 그대로 유효하다.
TABLE_KEYS = frozenset({
    'core_pce_3m', 'core_pce_yoy', 'supercore_pce_3m', 'infl_exp_1y',
    'unrate', 'payroll_3m', 'vu_ratio', 'eci_wages_yoy',
    'gdpnow', 'saving_rate', 'mortgage30',
    'ism_manufacturing', 'ism_services', 'sp_manufacturing', 'sp_services', 'sp_composite', 'cb_confidence',
    'real_policy_rate', 'policy_vs_rstar', 'ccc_oas', 'nfci',
    'ff_post_m1', 'ff_gap_m1', 'ff_implied_6m', 'ff_gap_6m',
    'vix', 'spy_trailing_pe', 'move', 'spread_de_2y', 'spread_jp_2y', 'wti_m1_m6', 'gvz',
})

# 값 자체가 차이라 늘 부호를 찍는 행(차이·변화 필드는 kind 와 무관하게 늘 부호)
SIGNED_VALUE = frozenset({'policy_vs_rstar', 'payroll_3m', 'ff_gap_m1', 'ff_gap_m2', 'ff_gap_3m', 'ff_gap_6m', 'ust2_minus_effr',
                          'wti_m1_m6', 'spread_de_2y', 'spread_gb_2y', 'spread_jp_2y', 'spread_de_10y',
                          'spread_gb_10y', 'spread_jp_10y'})
DECIMALS = {'pct': 2, 'pp': 2, 'bp': 0, 'index': 2, 'ratio': 2, 'usd': 2, 'persons_k': 0, 'k_units': 0,
            'count': 0, 'pctile': 0}
SURVEY_KEYS = ('ism_manufacturing', 'ism_services', 'sp_manufacturing', 'sp_services',
               'sp_composite', 'cb_confidence')
KEY_DECIMALS = {'real_ahe_index': 3, **dict.fromkeys(SURVEY_KEYS, 1)}
UNIT = {'pct': '%', 'pp': '%p', 'bp': 'bp', 'index': '', 'ratio': '배', 'usd': '달러', 'persons_k': 'K',
        'k_units': 'K', 'count': '', 'pctile': '%'}
MAX_DECIMALS = 3

# 원천 시리즈 — build_macro_lens.py 가 이 목록을 받는다
FRED_SERIES = (
    'PCEPILFE', 'IA001260M', 'PCETRIM12M159SFRBDAL', 'MEDCPIM158SFRBCLE', 'EXPINF1YR',
    'UNRATE', 'UNRATEMDLR', 'NROU', 'U6RATE', 'LNS12300060', 'LNS11300060', 'JTSJOL', 'UNEMPLOY',
    'JTSQUR', 'JTSHIR', 'JTSLDR', 'PAYEMS', 'USPBS', 'CES6562000001', 'USLAH', 'USCONS', 'USGOVT', 'MANEMP',
    'CES0500000003', 'CPIAUCSL', 'ECIWAG',
    'GDPNOW', 'PSAVERT', 'PERMIT', 'MORTGAGE30US',
    'DFEDTARL', 'DFEDTARU', 'EFFR', 'FEDTARMDLR', 'BAMLH0A3HYC', 'DRTSCILM', 'DRTSCIS', 'SUBLPDRCSN',
    'NFCI', 'WRESBAL', 'RRPONTSYD',
)
VOL_TICKERS = {'move': '^MOVE', 'vix': '^VIX', 'vix3m': '^VIX3M', 'ovx': '^OVX', 'gvz': '^GVZ'}
NAVER_CODES = {'de_2y': 'DE2YT=RR', 'gb_2y': 'GB2YT=RR', 'jp_2y': 'JP2YT=RR',
               'de_10y': 'DE10YT=RR', 'gb_10y': 'GB10YT=RR', 'jp_10y': 'JP10YT=RR'}
COUNTRY_KO = {'de': '독일', 'gb': '영국', 'jp': '일본'}


# ── 달력 열쇠 ────────────────────────────────────────────────────────────

def month_key(d):
    return str(d)[:7]


def quarter_key(d):
    s = str(d)
    return f'{s[:4]}-Q{(int(s[5:7]) - 1) // 3 + 1}'


def shift_month(key, n):
    y, m = int(key[:4]), int(key[5:7])
    i = y * 12 + (m - 1) + n
    return f'{i // 12:04d}-{i % 12 + 1:02d}'


def shift_quarter(key, n):
    y, q = int(key[:4]), int(key[6])
    i = y * 4 + (q - 1) + n
    return f'{i // 4:04d}-Q{i % 4 + 1}'


def by_month(rows):
    return {month_key(d): v for d, v in rows}


def by_quarter(rows):
    return {quarter_key(d): v for d, v in rows}


def ko_month(key):
    return f'{int(key[:4])}년 {int(key[5:7])}월'


def ko_quarter(key):
    return f'{int(key[:4])}년 {key[6]}분기'


def ko_day(d):
    d = str(d)
    return f'{int(d[5:7])}월 {int(d[8:10])}일'


def cut_future(rows, report_date):
    """원천 행 날짜 > report_date 인 행을 버린다(미래 전망·다음 날 봉)."""
    return [r for r in rows if str(r[0])[:10] <= report_date]


def latest_le(rows, date):
    """오래된→최신 행에서 날짜 ≤ date 인 마지막 행. 없으면 None."""
    out = None
    for r in rows:
        if str(r[0])[:10] <= date:
            out = r
        else:
            break
    return out


def minus_days(d, n):
    return (dt.date.fromisoformat(d) - dt.timedelta(days=n)).isoformat()


def minus_month(d):
    x = dt.date.fromisoformat(d)
    y, m = (x.year, x.month - 1) if x.month > 1 else (x.year - 1, 12)
    return dt.date(y, m, min(x.day, _cal.monthrange(y, m)[1])).isoformat()


# ── 기간 계산(달력 열쇠) ──────────────────────────────────────────────────

def annualized(m, key, n):
    a, b = m.get(key), m.get(shift_month(key, -n))
    if a is None or b is None or b <= 0:
        return None
    return ((a / b) ** (12 / n) - 1) * 100


def yoy(m, key, n=12, shift=shift_month):
    a, b = m.get(key), m.get(shift(key, -n))
    if a is None or b is None or b == 0:
        return None
    return (a / b - 1) * 100


def change(m, key, n):
    """X_t − X_{t−n}. 그 사이 달이 하나라도 없으면 None(업종 몫과 같은 규칙)."""
    ks = [shift_month(key, -i) for i in range(n + 1)]
    if any(m.get(k) is None for k in ks):
        return None
    return m[key] - m[ks[-1]]


def sector_share(sec, tot, key, n=3):
    """최근 n개월 업종 변화 합 ÷ 같은 기간 전체 변화 합 × 100. 분모 ≤ 0 이면 None."""
    a, b = change(sec, key, n), change(tot, key, n)
    if a is None or b is None or b <= 0:
        return None
    return a / b * 100


def ratio_same(a, b, key):
    x, y = a.get(key), b.get(key)
    if x is None or y is None or y == 0:
        return None
    return x / y


def lacking(maps, keys):
    """[(이름, 사전)] 에서 keys 중 빠진 (이름, 달) 목록."""
    return [(name, k) for name, m in maps for k in keys if m.get(k) is None]


def percentile(rows, value, report_date, days=PCTILE_DAYS, min_obs=PCTILE_MIN_OBS):
    """report_date 까지 최근 days 일 관측 중 value 이하 비중(%). 관측이 min_obs 보다 적으면 None."""
    lo = minus_days(report_date, days)
    xs = [v for d, v in rows if lo < str(d)[:10] <= report_date]
    if len(xs) < min_obs:
        return None
    return sum(1 for x in xs if x <= value) / len(xs) * 100


# ── 연방기금 선물(CME 방식) ───────────────────────────────────────────────

def ff_ticker(year, month):
    return f'ZQ{FF_CODES[month - 1]}{year % 100:02d}.CBT'


def next_month(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)


def ff_meeting_post(meeting, pre, avg_m, avg_next=None):
    """-> (post, n_pre, n_post, used). 새 금리는 회의 다음 날부터 — n_pre = 회의일, n_post = N − 회의일.

    회의 뒤 남은 날이 7일 미만이면 그 달 평균으로 역산하지 않고 다음 달 월물 평균을 회의 뒤 금리로 쓴다
    (남은 날이 적으면 가격 반올림 오차가 몇 배로 커진다)."""
    d = dt.date.fromisoformat(meeting)
    n = _cal.monthrange(d.year, d.month)[1]
    n_pre, n_post = d.day, n - d.day
    if n_post < FF_MIN_POST_DAYS:
        return avg_next, n_pre, n_post, 'next_month'
    if avg_m is None or pre is None:
        return None, n_pre, n_post, 'formula'
    return (n * avg_m - n_pre * pre) / n_post, n_pre, n_post, 'formula'


def clean_futures(rows, report_date):
    """[(date, close, volume)] → [(date, close)]: 앞 행 복사(종가·거래량 둘 다 같음)를 버리고 미래 봉을 자른다.

    야후 이연 월물은 전일 행을 그대로 복사해 둘 때가 있다(2026-09-24 ZQX26). 순서가 중요하다 — 복사 판정은
    원래 이웃끼리 하고, 그 뒤 글 날짜 뒤 봉을 버린다."""
    from common.weekly_sources import drop_copied_rows
    kept, _ = drop_copied_rows([[str(d)[:10], c, v] for d, c, v in rows])
    return [(d, c) for d, c in kept if d <= report_date]


def ff_contracts_for(meeting):
    d = dt.date.fromisoformat(meeting)
    n = _cal.monthrange(d.year, d.month)[1]
    if n - d.day < FF_MIN_POST_DAYS:
        return [ff_ticker(*next_month(d.year, d.month))]
    return [ff_ticker(d.year, d.month)]


def ff_path(meetings, pre, bars, on, exact=True):
    """두 회의의 회의 뒤 내재 금리. bars: {ticker: [(date, close)]}(이미 정리·자름).

    exact=True: 쓰는 월물의 마지막 봉이 on 과 같아야 한다. False: on 이하 마지막 공통 날짜(과거 비교용).
    -> [(post|None, why|None, 쓴 날짜|None)] 회의마다."""
    out = []
    prev_post = pre
    for mtg in meetings:
        if prev_post is None:
            out.append((None, '앞 회의의 내재 금리가 없어 이어서 계산할 수 없다', None))
            continue
        tickers = ff_contracts_for(mtg)
        price, day, why = None, None, None
        t = tickers[0]
        rows = bars.get(t)
        if not rows:
            why = f'{t.split(".")[0]} 월물 시세를 받지 못했다'
        else:
            last = latest_le(rows, on)
            if last is None:
                why = f'{t.split(".")[0]} 월물에 {on} 이전 봉이 없다'
            elif exact and last[0] != on:
                why = f'{t.split(".")[0]} 월물 마지막 봉이 {last[0]} — 글 날짜 {on} 값이 아니다'
            else:
                price, day = last[1], last[0]
        if price is None:
            out.append((None, why, None))
            prev_post = None
            continue
        avg = 100 - price
        d = dt.date.fromisoformat(mtg)
        if t == ff_ticker(d.year, d.month):
            post = ff_meeting_post(mtg, prev_post, avg)[0]
        else:
            post = ff_meeting_post(mtg, prev_post, None, avg_next=avg)[0]
        out.append((post, None, day))
        prev_post = post
    return out


# ── WTI 월물 ──────────────────────────────────────────────────────────────

def cl_ticker(year, month):
    return f'CL{FF_CODES[month - 1]}{year % 100:02d}.NYM'


def cl_candidates(report_date, n=3):
    """근월 후보(글 날짜 다음 달부터 n개)와 각 후보의 6번째 월물(근월 + 5개월)."""
    d = dt.date.fromisoformat(report_date)
    y, m = d.year, d.month
    out = []
    for _ in range(n):
        y, m = next_month(y, m)
        y6, m6 = y, m
        for _ in range(5):
            y6, m6 = next_month(y6, m6)
        out.append((cl_ticker(y, m), cl_ticker(y6, m6)))
    return out


# ── 숫자 꼴 ───────────────────────────────────────────────────────────────

def _r(x, n=4):
    return None if x is None else round(float(x), n)


def fmt(v, kind, signed=False, decimals=None):
    """칸에 찍을 글자. None 이면 「—」 자리(표식 없이).

    숫자열 하나(배율 사슬 금지), 단위는 kind 의 것, 0 이 아닌 값이 0 으로 찍히면 자리를 한 자리씩
    최대 셋째 자리까지 늘리고 그래도 0 이면 None — 「0.0%」 ← 0.04 는 채우기가 「모양」으로 되돌린다."""
    if v is None:
        return None
    v = float(v)
    if kind == 'usd_b':
        if abs(v) >= 1000:
            n, unit, d = v / 1000, '조 달러', 2
        else:
            n, unit, d = v * 10, '억 달러', 0
    else:
        n, unit = v, UNIT[kind]
        d = DECIMALS[kind] if decimals is None else decimals
    # 반올림은 채우기(fill._shape)와 같게 — repr 의 Decimal 을 ROUND_HALF_UP. 파이썬 round·f-string 은
    # 짝수 쪽으로 반올림해 72.5bp 를 「72bp」로 찍고 채우기는 73 으로 다시 찍어 「자료와 다름」이 된다.
    mag = Decimal(repr(abs(n)))

    def q(dd):
        return mag.quantize(Decimal(1).scaleb(-dd), rounding=ROUND_HALF_UP)

    if mag == 0:
        # 정확히 0 인 값은 0 으로 찍는다(12/02 대출 태도 직전 0.0%) — 부호 없이. 아래 자리 늘리기는 0 이 아닌 값만
        return f'{q(d):,.{d}f}{unit}'
    while q(d) == 0 and d < MAX_DECIMALS:
        d += 1
    if q(d) == 0:
        return None
    body = f'{q(d):,.{d}f}'
    sign = '-' if n < 0 else ('+' if signed else '')
    return f'{sign}{body}{unit}'


# ── 행 ────────────────────────────────────────────────────────────────────

FIELDS = ('value', 'prev', 'benchmark', 'gap', 'chg_1w', 'chg_1m', 'pctile')


def make_row(key, *, report_date, value=None, prev=None, benchmark=None, gap=None, chg_1w=None, chg_1m=None,
             pctile=None, observed_at=None, ref_period=None, released_at=None, note_ko=None, nd=4):
    label, ring, asset, kind, freq, source = META[key]
    if value is None:
        # 값이 없는 행은 missing 에 올라 칸 전체가 무효다 — 직전·변화만 찍히면 표가 무효 칸을 싣는다
        prev = benchmark = gap = chg_1w = chg_1m = pctile = None
    obs = observed_at if observed_at and observed_at <= report_date else report_date
    return {'label_ko': label, 'ring': ring, 'asset': asset, 'kind': kind, 'in_table': key in TABLE_KEYS,
            'value': _r(value, nd), 'prev': _r(prev, nd), 'benchmark': _r(benchmark, nd), 'gap': _r(gap, nd),
            'chg_1w': _r(chg_1w, nd), 'chg_1m': _r(chg_1m, nd), 'pctile': _r(pctile, 1),
            'freq': freq, 'observed_at': obs,
            'ref_period': ref_period if value is not None else None,
            'released_at': released_at, 'source_ko': source, 'note_ko': note_ko}


class _Book:
    def __init__(self, report_date, inputs):
        self.rd = report_date
        self.inputs = inputs
        fred = inputs.get('fred') or {}
        self.fred = {k: cut_future([(str(d)[:10], float(v)) for d, v in rows], report_date)
                     for k, rows in fred.items()}
        self.fred_err = inputs.get('fred_err') or {}
        self.rows = {}
        self.missing = []

    def series(self, sid):
        return self.fred.get(sid)

    def why_absent(self, sid):
        return self.fred_err.get(sid) or f'FRED {sid} 를 받지 못했다'

    def put(self, key, value, why=None, series='', **kw):
        if value is None:
            self.missing.append({'key': key, 'series': series, 'why': why or '값을 계산하지 못했다'})
        self.rows[key] = make_row(key, report_date=self.rd, value=value, **kw)

    def need(self, *sids):
        """빠진 시리즈가 있으면 (None, 사유)."""
        for s in sids:
            if not self.series(s):
                if s in self.fred:
                    return f'FRED {s} 에 글 날짜 이전 행이 없다'
                return self.why_absent(s)
        return None


def _monthly_calc(b, key, sids, fn, *, label_series=None, benchmark=None, note=None, nd=4, why_fn=None):
    """월간 계산 행: t = 모든 시리즈가 가진 마지막 달. value = fn(t), prev = fn(t−1)."""
    series = label_series or '·'.join(sids)
    miss = b.need(*sids)
    if miss:
        b.put(key, None, miss, series)
        return
    maps = [by_month(b.series(s)) for s in sids]
    t = min(max(m) for m in maps)
    v = fn(maps, t)
    why = None
    if v is None:
        why = why_fn(maps, t) if why_fn else f'{ko_month(t)} 기준 계산에 필요한 달이 없다'
    p = fn(maps, shift_month(t, -1))
    gap = None if v is None or benchmark is None else round(v, nd) - benchmark
    b.put(key, v, why, series, prev=p, benchmark=benchmark if v is not None else None, gap=gap,
          observed_at=f'{t}-01', ref_period=ko_month(t), note_ko=note, nd=nd)


def _lack_why(names, keys_fn, what):
    def why(maps, t):
        lack = lacking(list(zip(names, maps)), keys_fn(t))
        if lack:
            return ', '.join(f'{k} {n}' for n, k in lack) + f' 없음 — {what} 계산 불가'
        return f'{ko_month(t)} {what} 계산 불가'
    return why


def _level_row(b, key, sid, *, quarterly=False, benchmark=None, note=None, ref_suffix=''):
    """수준 그대로인 월간·분기 행. prev = 직전 달(분기) 같은 열쇠."""
    miss = b.need(sid)
    if miss:
        b.put(key, None, miss, sid)
        return
    rows = b.series(sid)
    d, v = rows[-1]
    if quarterly:
        m = by_quarter(rows)
        k = quarter_key(d)
        prev = m.get(shift_quarter(k, -1))
        ref = ko_quarter(k)
    else:
        m = by_month(rows)
        k = month_key(d)
        prev = m.get(shift_month(k, -1))
        ref = ko_month(k)
    gap = None if benchmark is None else round(v, 4) - benchmark
    b.put(key, v, None, sid, prev=prev, benchmark=benchmark, gap=gap, observed_at=d, ref_period=ref + ref_suffix,
          note_ko=note)


def _daily_stats(rows, nd=4, scale=1.0):
    """일간·주간 열: (관측일, 값, 직전, 1주 변화, 1달 변화). 변화는 관측일 기준."""
    d, v = rows[-1]
    prev = rows[-2][1] * scale if len(rows) > 1 else None
    w = latest_le(rows, minus_days(d, 7))
    mo = latest_le(rows, minus_month(d))
    c1w = None if w is None else round(v * scale, nd) - round(w[1] * scale, nd)
    c1m = None if mo is None else round(v * scale, nd) - round(mo[1] * scale, nd)
    return d, v * scale, prev, c1w, c1m


def _daily_row(b, key, sid, *, scale=1.0, chg=True, nd=4, note=None):
    miss = b.need(sid)
    if miss:
        b.put(key, None, miss, sid)
        return
    d, v, prev, c1w, c1m = _daily_stats(b.series(sid), nd, scale)
    b.put(key, v, None, sid, prev=prev, chg_1w=c1w if chg else None, chg_1m=c1m if chg else None,
          observed_at=d, ref_period=ko_day(d), note_ko=note, nd=nd)


# ── 고리별 ────────────────────────────────────────────────────────────────

def _inflation(b):
    pce = 'PCEPILFE'
    _monthly_calc(b, 'core_pce_3m', [pce], lambda ms, t: annualized(ms[0], t, 3), benchmark=PCE_TARGET,
                  why_fn=_lack_why([pce], lambda t: [t, shift_month(t, -3)], '3개월 연율'))
    _monthly_calc(b, 'core_pce_6m', [pce], lambda ms, t: annualized(ms[0], t, 6), benchmark=PCE_TARGET,
                  why_fn=_lack_why([pce], lambda t: [t, shift_month(t, -6)], '6개월 연율'))
    _monthly_calc(b, 'core_pce_yoy', [pce], lambda ms, t: yoy(ms[0], t), benchmark=PCE_TARGET,
                  why_fn=_lack_why([pce], lambda t: [t, shift_month(t, -12)], '전년비'))
    _monthly_calc(b, 'supercore_pce_3m', ['IA001260M'], lambda ms, t: annualized(ms[0], t, 3),
                  benchmark=PCE_TARGET, note='원지수가 소수 첫째 자리라 3개월 연율에 반올림 잡음이 있다',
                  why_fn=_lack_why(['IA001260M'], lambda t: [t, shift_month(t, -3)], '3개월 연율'))
    _level_row(b, 'trimmed_pce_yoy', 'PCETRIM12M159SFRBDAL', benchmark=PCE_TARGET)
    _level_row(b, 'median_cpi', 'MEDCPIM158SFRBCLE', note='전월 대비 변화를 연율로 바꾼 값(전년비 아님)')
    _level_row(b, 'infl_exp_1y', 'EXPINF1YR')


def _labor(b):
    # 실업률: 기준선 = SEP 장기 실업률 중간값(≤ report_date 마지막)
    bench = None
    if b.series('UNRATEMDLR'):
        bench = b.series('UNRATEMDLR')[-1][1]
    _level_row(b, 'unrate', 'UNRATE', benchmark=bench,
               note='기준선은 연준 SEP 장기 실업률 중간값' if bench is not None else None)
    _level_row(b, 'u_star_cbo', 'NROU', quarterly=True, note='CBO 추정치 — 글 날짜 이후 전망 행은 뺐다')
    _level_row(b, 'u6', 'U6RATE')
    _level_row(b, 'prime_epop', 'LNS12300060', note='25-54세')
    _level_row(b, 'prime_lfpr', 'LNS11300060', note='25-54세')
    _monthly_calc(b, 'vu_ratio', ['JTSJOL', 'UNEMPLOY'], lambda ms, t: ratio_same(ms[0], ms[1], t),
                  note='같은 달 구인 건수 ÷ 실업자 수')
    _level_row(b, 'quits_rate', 'JTSQUR')
    _level_row(b, 'hires_rate', 'JTSHIR')
    _level_row(b, 'layoffs_rate', 'JTSLDR')
    for key, sid in (('share_pbs', 'USPBS'), ('share_health', 'CES6562000001'), ('share_lah', 'USLAH'),
                     ('share_cons', 'USCONS'), ('share_gov', 'USGOVT'), ('share_mfg', 'MANEMP')):
        _monthly_calc(
            b, key, [sid, 'PAYEMS'], lambda ms, t: sector_share(ms[0], ms[1], t),
            note='최근 3개월 업종 증감 합 ÷ 같은 기간 비농업 고용 증감 합',
            why_fn=lambda ms, t, sid=sid: (
                f'{ko_month(t)} 기준 3개월 비농업 고용 증감 합이 0 이하라 몫을 계산하지 않는다'
                if (change(ms[1], t, 3) or 0) <= 0 and not lacking([(sid, ms[0]), ('PAYEMS', ms[1])],
                                                                    [shift_month(t, -i) for i in range(4)])
                else _lack_why([sid, 'PAYEMS'], lambda t: [shift_month(t, -i) for i in range(4)], '3개월 몫')(ms, t)))
    _monthly_calc(b, 'payroll_3m', ['PAYEMS'], lambda ms, t: change(ms[0], t, 3),
                  why_fn=_lack_why(['PAYEMS'], lambda t: [shift_month(t, -i) for i in range(4)], '3개월 증감'))
    ahe, cpi = 'CES0500000003', 'CPIAUCSL'

    def real(ms, t):
        r = ratio_same(ms[0], ms[1], t)
        return None if r is None else r * 100

    _monthly_calc(b, 'real_ahe_index', [ahe, cpi], real, note='명목 시간당 임금 ÷ CPI × 100')

    def real_yoy(ms, t):
        a, p = real(ms, t), real(ms, shift_month(t, -12))
        return None if a is None or p is None else (a / p - 1) * 100

    def real_yoy_why(ms, t):
        k = shift_month(t, -12)
        lack = [n for n, m in (('임금', ms[0]), ('CPI', ms[1])) if m.get(k) is None]
        if lack:
            return f'{k} {"·".join(lack)} 미발표로 전년비 계산 불가'
        return f'{ko_month(t)} 실질임금 전년비 계산 불가'

    _monthly_calc(b, 'real_ahe_yoy', [ahe, cpi], real_yoy, why_fn=real_yoy_why)
    # 고용비용지수: 분기 열쇠로 4분기 전
    miss = b.need('ECIWAG')
    if miss:
        b.put('eci_wages_yoy', None, miss, 'ECIWAG')
    else:
        rows = b.series('ECIWAG')
        m = by_quarter(rows)
        t = quarter_key(rows[-1][0])
        v = yoy(m, t, 4, shift_quarter)
        p = yoy(m, shift_quarter(t, -1), 4, shift_quarter)
        b.put('eci_wages_yoy', v, None if v is not None else f'{shift_quarter(t, -4)} ECIWAG 없음 — 전년비 계산 불가',
              'ECIWAG', prev=p, observed_at=rows[-1][0], ref_period=ko_quarter(t))


def _growth(b, as_of_kst):
    miss = b.need('GDPNOW')
    if miss:
        b.put('gdpnow', None, miss, 'GDPNOW')
    else:
        d, v = b.series('GDPNOW')[-1]
        b.put('gdpnow', v, None, 'GDPNOW', observed_at=d, ref_period=ko_quarter(quarter_key(d)) + ' 전망',
              note_ko=f'{ko_day(as_of_kst)} 수집 값 — 같은 분기 값이 발표 때마다 덮어써진다')
    _level_row(b, 'saving_rate', 'PSAVERT')
    _level_row(b, 'permits', 'PERMIT')
    miss = b.need('MORTGAGE30US')
    if miss:
        b.put('mortgage30', None, miss, 'MORTGAGE30US')
    else:
        rows = b.series('MORTGAGE30US')
        d, v = rows[-1]
        b.put('mortgage30', v, None, 'MORTGAGE30US', prev=rows[-2][1] if len(rows) > 1 else None,
              observed_at=d, ref_period=ko_day(d) + ' 주')
    surveys = b.inputs.get('surveys') or {}
    errors = b.inputs.get('survey_errors') or {}
    for key in SURVEY_KEYS:
        row = surveys.get(key)
        if not row:
            if key in errors:
                b.put(key, None, errors[key])
            continue
        ref = ko_month(row['ref_month'])
        phase = {'flash': ' 속보치', 'final': ' 확정치'}.get(row.get('stage'), '')
        benchmark = None if key == 'cb_confidence' else 50
        gap = row['value'] - benchmark if benchmark is not None else None
        b.put(key, row['value'], prev=row['previous'], benchmark=benchmark, gap=gap,
              observed_at=row['released_at'], released_at=row['released_at'], ref_period=ref + phase)
        b.rows[key].update({field: row[field] for field in
                            ('stage', 'release_doc', 'publisher_url', 'pdf_url', 'source_url') if field in row})


def _financial(b):
    _daily_row(b, 'fed_target_lower', 'DFEDTARL', chg=False)
    _daily_row(b, 'fed_target_upper', 'DFEDTARU', chg=False)
    _daily_row(b, 'effr', 'EFFR')
    # 실질 정책금리 = 최근 EFFR − 최근 1년 기대(월간). 날짜는 느린 쪽(기대 인플레이션 달)으로.
    rpr = None
    miss = b.need('EFFR', 'EXPINF1YR')
    if miss:
        b.put('real_policy_rate', None, miss, 'EFFR·EXPINF1YR')
    else:
        (de, e), (dx, x) = b.series('EFFR')[-1], b.series('EXPINF1YR')[-1]
        rpr = round(e, 4) - round(x, 4)
        b.put('real_policy_rate', rpr, None, 'EFFR·EXPINF1YR', observed_at=dx, ref_period=ko_month(month_key(dx)),
              note_ko=f'실효금리 {de} 관측 − 1년 기대인플레이션 {dx[:7]} 값({dx})')
    rstar = None
    miss = b.need('FEDTARMDLR')
    if miss:
        b.put('r_star_sep', None, miss, 'FEDTARMDLR')
    else:
        d, v = b.series('FEDTARMDLR')[-1]
        rstar = round(v, 4) - RSTAR_INFL
        b.put('r_star_sep', rstar, None, 'FEDTARMDLR', observed_at=d, ref_period=f'{ko_month(month_key(d))} SEP',
              note_ko=f'SEP 장기 정책금리 중간값 {v:g}% − 물가 목표 {RSTAR_INFL:g}%')
    if rpr is None or rstar is None:
        b.put('policy_vs_rstar', None, '실질 정책금리나 중립 실질금리가 없다', 'EFFR·EXPINF1YR·FEDTARMDLR')
    else:
        r = b.rows['real_policy_rate']
        b.put('policy_vs_rstar', round(rpr, 4) - round(rstar, 4), None, 'EFFR·EXPINF1YR·FEDTARMDLR',
              observed_at=r['observed_at'], ref_period=r['ref_period'])
    _daily_row(b, 'ccc_oas', 'BAMLH0A3HYC', scale=100.0, nd=2, note='ICE 원값(%)을 bp 로 바꿨다')
    _level_row(b, 'sloos_ci_large', 'DRTSCILM', quarterly=True, ref_suffix=' 조사')
    _level_row(b, 'sloos_ci_small', 'DRTSCIS', quarterly=True, ref_suffix=' 조사')
    _level_row(b, 'sloos_cre', 'SUBLPDRCSN', quarterly=True, ref_suffix=' 조사')
    for key, sid, scale in (('nfci', 'NFCI', 1.0), ('reserves', 'WRESBAL', 1e-3)):
        miss = b.need(sid)
        if miss:
            b.put(key, None, miss, sid)
            continue
        rows = b.series(sid)
        d, v = rows[-1]
        b.put(key, v * scale, None, sid, prev=rows[-2][1] * scale if len(rows) > 1 else None,
              observed_at=d, ref_period=ko_day(d) + ' 주',
              note_ko='원값 백만 달러를 십억 달러로' if key == 'reserves' else None)
    _daily_row(b, 'on_rrp', 'RRPONTSYD', chg=False)


def _fedpath(b, yf):
    meetings = [str(m)[:10] for m in (b.inputs.get('meetings') or [])]
    target = [m for m in meetings if m > b.rd][:2]
    b.fomc_meetings = target
    bars = {t: clean_futures(rows, b.rd) for t, rows in yf.items() if t.startswith('ZQ')}
    effr = b.series('EFFR')
    lo, hi = b.series('DFEDTARL'), b.series('DFEDTARU')
    mid = (lo[-1][1] + hi[-1][1]) / 2 if lo and hi else None
    reason = b.inputs.get('fomc_reason') or 'FOMC 일정을 읽지 못했다'
    results = [(None, f'다음 FOMC 회의 일정이 없다 — {reason}', None)] * 2
    if len(target) == 2 and effr:
        results = ff_path(target, effr[-1][1], bars, b.rd)
    elif len(target) == 2:
        results = [(None, b.need('EFFR'), None)] * 2

    def past(on):
        if len(target) != 2:
            return [None, None]
        pre = latest_le(effr or [], on)
        if pre is None:
            return [None, None]
        return [p for p, _, _ in ff_path(target, pre[1], bars, on, exact=False)]

    w, mo = past(minus_days(b.rd, 7)), past(minus_month(b.rd))
    for i, (post, why, day) in enumerate(results):
        n = i + 1
        mtg = target[i] if i < len(target) else None
        ref = f'{ko_day(mtg)} 회의' if mtg else None
        tick = ', '.join(ff_contracts_for(mtg)) if mtg else 'ZQ'
        c1w = None if post is None or w[i] is None else round(post, 4) - round(w[i], 4)
        c1m = None if post is None or mo[i] is None else round(post, 4) - round(mo[i], 4)
        note = f'선행 금리는 실효금리 {effr[-1][0]} 관측' if (effr and post is not None and n == 1) else None
        b.put(f'ff_post_m{n}', post, why, tick, chg_1w=c1w, chg_1m=c1m, observed_at=day, ref_period=ref,
              note_ko=note)
        if post is not None and mid is None:
            b.put(f'ff_gap_m{n}', None, '정책금리 목표 범위를 받지 못했다', 'DFEDTARL·DFEDTARU')
        else:
            gap = None if post is None else (round(post, 4) - mid) * 100
            b.put(f'ff_gap_m{n}', gap, why, tick,
                  chg_1w=None if c1w is None else c1w * 100, chg_1m=None if c1m is None else c1m * 100,
                  observed_at=day, ref_period=ref, nd=2,
                  note_ko=f'목표 범위 중간 {mid:g}%' if mid is not None and post is not None else None)
    _ff_horizon(b, bars, mid)
    us = (b.inputs.get('us_yields') or {}).get('2Y') or {}
    if us.get('level') is None or not effr:
        b.put('ust2_minus_effr', None,
              '2년물 16:00 ET 값이 없다' if us.get('level') is None else b.need('EFFR'), '2Y·EFFR')
    else:
        d = str(us.get('date') or b.rd)[:10]
        b.put('ust2_minus_effr', (round(us['level'], 4) - round(effr[-1][1], 4)) * 100, None, '2Y·EFFR',
              observed_at=d, ref_period=ko_day(d), nd=2,
              note_ko=f'2년물 {d} 16:00 ET 컷 − 실효금리 {effr[-1][0]} 관측')


def ff_horizon_month(report_date, months):
    """report_date 달 + months 개월의 (연, 월)."""
    k = shift_month(month_key(report_date), months)
    return int(k[:4]), int(k[5:7])


def _ff_horizon(b, bars, mid):
    """3·6개월 뒤 월물: 회의 역산 없이 100 − 가격(그 달 평균 실효금리 내재값). 최신성 규칙은 회의 행과 같다."""
    for n in (3, 6):
        y, m = ff_horizon_month(b.rd, n)
        t = ff_ticker(y, m)
        name = t.split('.')[0]
        ref = f'{y}년 {m}월물'
        rows = bars.get(t)
        last = latest_le(rows or [], b.rd)
        why = None
        if not rows:
            why = f'{name} 월물 시세를 받지 못했다'
        elif last is None or last[0] != b.rd:
            why = f'{name} 월물 마지막 봉이 {last[0] if last else "없음"} — 글 날짜 {b.rd} 값이 아니다'
        if why:
            b.put(f'ff_implied_{n}m', None, why, t)
            b.put(f'ff_gap_{n}m', None, why, t)
            continue
        v = round(100 - last[1], 4)

        def at(on):
            p = latest_le(rows, on)
            return None if p is None else round(100 - p[1], 4)

        w, mo = at(minus_days(b.rd, 7)), at(minus_month(b.rd))
        c1w = None if w is None else v - w
        c1m = None if mo is None else v - mo
        b.put(f'ff_implied_{n}m', v, None, t, chg_1w=c1w, chg_1m=c1m, observed_at=last[0], ref_period=ref,
              note_ko='그 달 평균 실효금리의 시장 내재값(100 − 가격), 회의별 역산 없음')
        if mid is None:
            b.put(f'ff_gap_{n}m', None, '정책금리 목표 범위를 받지 못했다', 'DFEDTARL·DFEDTARU')
        else:
            b.put(f'ff_gap_{n}m', (v - mid) * 100, None, t,
                  chg_1w=None if c1w is None else c1w * 100, chg_1m=None if c1m is None else c1m * 100,
                  observed_at=last[0], ref_period=ref, nd=2, note_ko=f'목표 범위 중간 {mid:g}%')


def _vol_row(b, key, rows, why):
    if not rows:
        b.put(key, None, why or f'{VOL_TICKERS[key]} 시세를 받지 못했다', VOL_TICKERS[key])
        return
    d, v, prev, c1w, c1m = _daily_stats(rows)
    pc = percentile(rows, v, d)
    b.put(key, v, None, VOL_TICKERS[key], prev=prev, chg_1w=c1w, chg_1m=c1m, pctile=pc, observed_at=d,
          ref_period=ko_day(d), note_ko='백분위는 최근 2년 일별 종가 기준' if pc is not None else '2년 이력이 모자라 백분위 없음')


def _spreads(b):
    us = b.inputs.get('us_yields') or {}
    naver = {k: cut_future(sorted((str(d)[:10], float(v)) for d, v in rows), b.rd)
             for k, rows in (b.inputs.get('naver') or {}).items()}
    nerr = b.inputs.get('naver_err') or {}
    hist = b.inputs.get('yield_hist') or {}
    for suffix, code in NAVER_CODES.items():
        cc, tenor = suffix.split('_')
        key = f'spread_{suffix}'
        u = us.get(tenor.upper()) or {}
        rows = naver.get(code)
        if u.get('level') is None:
            b.put(key, None, f'미국 {tenor.upper()} 16:00 ET 값이 없다', code)
            continue
        if not rows:
            b.put(key, None, nerr.get(code) or f'네이버 {code} 종가를 받지 못했다', code)
            continue
        ud = str(u.get('date') or b.rd)[:10]
        f = latest_le(rows, ud)
        if f is None:
            b.put(key, None, f'네이버 {code} 에 {ud} 이전 종가가 없다', code)
            continue
        val = (round(u['level'], 4) - round(f[1], 4)) * 100

        def spread_at(us_v, on):
            g = latest_le(rows, on)
            return None if us_v is None or g is None else (round(us_v, 4) - round(g[1], 4)) * 100

        w = spread_at(u.get('week_ago'), str(u.get('week_ago_date') or '')[:10]) if u.get('week_ago_date') else None
        # 1달 전: 같은 16:00 ET 컷 기준 미국 값이 있을 때만(옛 종가 기준은 섞지 않는다)
        target = minus_month(ud)
        hk = [k for k in sorted(hist) if k <= target and k > minus_days(target, 7)]
        mo = spread_at((hist[hk[-1]] or {}).get(tenor.upper()), hk[-1]) if hk else None
        note = f'각국 현지 마감 기준 — 미국 {ud} 16:00 ET 컷, {COUNTRY_KO[cc]} {f[0]} 현지 마감'
        if mo is None:
            note += '. 1달 전 16:00 ET 컷 값이 없어 1달 변화는 비웠다'
        b.put(key, val, None, code, chg_1w=None if w is None else round(val, 2) - round(w, 2),
              chg_1m=None if mo is None else round(val, 2) - round(mo, 2), observed_at=ud, ref_period=ko_day(ud),
              note_ko=note, nd=2)


def _wti(b, yf):
    for front, sixth in cl_candidates(b.rd):
        fr = clean_futures(yf.get(front) or [], b.rd)
        if fr and fr[-1][0] == b.rd:
            sx = clean_futures(yf.get(sixth) or [], b.rd)
            name = f'{front.split(".")[0]}·{sixth.split(".")[0]}'
            if not sx or sx[-1][0] != b.rd:
                last = sx[-1][0] if sx else '없음'
                b.put('wti_m1_m6', None, f'{sixth.split(".")[0]} 마지막 봉 {last} — 글 날짜 {b.rd} 값이 아니다', name)
                return
            val = round(fr[-1][1], 4) - round(sx[-1][1], 4)
            sm = dict(sx)

            def at(on):
                common = [d for d, _ in fr if d <= on and d in sm]
                if not common:
                    return None
                d = common[-1]
                return round(dict(fr)[d], 4) - round(sm[d], 4)

            w, mo = at(minus_days(b.rd, 7)), at(minus_month(b.rd))
            b.put('wti_m1_m6', val, None, name, chg_1w=None if w is None else val - w,
                  chg_1m=None if mo is None else val - mo, observed_at=b.rd, ref_period=ko_day(b.rd),
                  note_ko=f'{front.split(".")[0]} − {sixth.split(".")[0]}, 양수면 백워데이션')
            return
    b.put('wti_m1_m6', None, f'WTI 근월 후보({", ".join(f for f, _ in cl_candidates(b.rd))})에 글 날짜 봉이 없다',
          'CL')


def _priced(b, yf):
    yerr = b.inputs.get('yf_err') or {}
    for key in ('move', 'gvz'):
        t = VOL_TICKERS[key]
        _vol_row(b, key, cut_future([(str(d)[:10], float(c)) for d, c, *_ in (yf.get(t) or [])], b.rd),
                 yerr.get(t))
    _spreads(b)
    for key in ('vix', 'vix3m'):
        t = VOL_TICKERS[key]
        _vol_row(b, key, cut_future([(str(d)[:10], float(c)) for d, c, *_ in (yf.get(t) or [])], b.rd),
                 yerr.get(t))
    pe = b.inputs.get('spy_pe')
    if pe is None:
        b.put('spy_trailing_pe', None, b.inputs.get('spy_pe_err') or 'SPY 후행 P/E 를 받지 못했다', 'SPY')
    else:
        b.put('spy_trailing_pe', pe, None, 'SPY', observed_at=b.rd, ref_period=ko_day(b.rd),
              note_ko='야후 종목 정보의 수집 시점 값(날짜 붙은 봉이 아니다)')
    _wti(b, yf)
    t = VOL_TICKERS['ovx']
    _vol_row(b, 'ovx', cut_future([(str(d)[:10], float(c)) for d, c, *_ in (yf.get(t) or [])], b.rd), yerr.get(t))


# 발표일은 calendar.json 의 발표 행에 있을 때만 적는다(지어내지 않는다). 그 파일은 앞으로 열흘 일정이라
# 지난 발표는 대개 없다 — 그러면 null 이고 표는 「수집 M월 D일」을 찍는다.
RELEASE_SLUG = {'core_pce_3m': 'pce', 'core_pce_6m': 'pce', 'core_pce_yoy': 'pce', 'supercore_pce_3m': 'pce',
                'saving_rate': 'pce', 'unrate': 'employment', 'u6': 'employment', 'prime_epop': 'employment',
                'prime_lfpr': 'employment', 'payroll_3m': 'employment', 'share_pbs': 'employment',
                'share_health': 'employment', 'share_lah': 'employment', 'share_cons': 'employment',
                'share_gov': 'employment', 'share_mfg': 'employment', 'quits_rate': 'jolts',
                'hires_rate': 'jolts', 'layoffs_rate': 'jolts', 'permits': 'housing-starts'}


def _released(rows, cal, report_date):
    cal = cal or {}
    events = [e for e in (cal.get('events') or []) + (cal.get('collection_events') or [])
              if isinstance(e, dict) and e.get('kind') == 'release']
    for key, slug in RELEASE_SLUG.items():
        r = rows.get(key)
        if not r or r['value'] is None or r['freq'] != 'monthly':
            continue
        y, m = int(r['observed_at'][:4]), int(r['observed_at'][5:7])
        month_end = dt.date(y, m, _cal.monthrange(y, m)[1]).isoformat()
        hits = sorted(str(e.get('date'))[:10] for e in events
                      if str(e.get('key', '')).startswith(f'release-{slug}-')
                      and month_end < str(e.get('date'))[:10] <= report_date)
        if hits:
            r['released_at'] = hits[0]          # 그 달 자료가 처음 나온 날


def build(inputs, report_date, *, as_of_kst, collected_at, run_id=None, source='FRED·야후·네이버'):
    """원천 행 → macro_lens.json 객체 전체. 빠진 원천은 그 행만 null + missing."""
    from common import collect_status as C
    inputs = inputs or {}
    b = _Book(report_date, inputs)
    b.fomc_meetings = []
    yf = inputs.get('yf') or {}
    _inflation(b)
    _labor(b)
    _growth(b, as_of_kst)
    _financial(b)
    _fedpath(b, yf)
    _priced(b, yf)
    rows = {k: b.rows[k] for k in META if k in b.rows}
    _released(rows, inputs.get('calendar'), report_date)
    status = 'partial' if b.missing else 'ok'
    return {'report_date': report_date, 'collected_at': collected_at,
            'collect': C.build(status, report_date, source, missing=[m['key'] for m in b.missing],
                               empty='has_data', run=run_id),
            'fomc': {'as_of_kst': as_of_kst, 'meetings': [{'date': m} for m in b.fomc_meetings]},
            'missing': b.missing, 'rows': rows}


# ── 표 ───────────────────────────────────────────────────────────────────

def _field_kind(kind, field):
    if field == 'pctile':
        return 'pctile'
    if field in ('gap', 'chg_1w', 'chg_1m') and kind == 'pct':
        return 'pp'
    return kind


def cell(key, row, field):
    """숫자 칸 하나 — 찍을 수 있으면 data-ref span, 아니면 「—」(표식 없이)."""
    v = row.get(field)
    kind = _field_kind(row['kind'], field)
    signed = field in ('gap', 'chg_1w', 'chg_1m') or (field in ('value', 'prev') and key in SIGNED_VALUE)
    dec = KEY_DECIMALS.get(key) if kind == row['kind'] and field != 'pctile' else None
    text = fmt(v, kind, signed, decimals=dec)
    if text is None:
        return '—'
    return f'<span data-ref="ml:rows.{key}.{field}">{_html.escape(text)}</span>'


def _extra(key, row):
    parts = []
    for field, label in (('benchmark', '기준'), ('gap', '차이'), ('pctile', '2년 백분위'),
                         ('chg_1w', '1주'), ('chg_1m', '1개월')):
        if row.get(field) is not None:
            parts.append(f'{label} {cell(key, row, field)}')
    return ' · '.join(parts) if parts else '—'


def _when(row, collected_kst):
    if row['value'] is None:
        return '—'
    if row['freq'] == 'daily':
        return f'관측 {ko_day(row["observed_at"])}'
    if row.get('released_at'):
        return f'발표 {ko_day(row["released_at"])}'
    return f'수집 {ko_day(collected_kst)}'


def render_tables(lens, rings=RINGS):
    """고리마다 `<!--T:lens-<ring>-->…<!--/T:lens-<ring>-->` 조각. 작성자는 그대로 끼운다. `TABLE_KEYS` 행만."""
    collected = (lens.get('fomc') or {}).get('as_of_kst') or lens['report_date']
    head = ''.join(f'<th>{h}</th>' for h in HEAD)
    out = []
    for ring in rings:
        trs = []
        for key, row in lens['rows'].items():
            if row['ring'] != ring or key not in TABLE_KEYS:
                continue
            cells = (_html.escape(row['label_ko']), cell(key, row, 'value'),
                     _html.escape(row['ref_period']) if row.get('ref_period') else '—',
                     _extra(key, row), cell(key, row, 'prev'), _when(row, collected))
            asset = f' data-asset="{row["asset"]}"' if row.get('asset') else ''
            trs.append(f'<tr data-lens-row="{key}"{asset}>'
                       + ''.join(f'<td data-label="{h}">{c}</td>' for h, c in zip(HEAD, cells)) + '</tr>')
        out.append(f'<!--T:lens-{ring}--><div class="tbl-scroll"><table class="lens-tbl" data-lens="{ring}">'
                   f'<thead><tr>{head}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'
                   f'<!--/T:lens-{ring}-->')
    return '\n'.join(out) + '\n'
