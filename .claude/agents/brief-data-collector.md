---
name: brief-data-collector
description: US 모닝브리프 데이터 수집·검증 담당. yfinance/FRED 시세, 30분봉 장중 궤적, 수익률 커브 차트, 웹 리서치(시황 동인·메모리·AI 인프라·경제지표 캘린더)를 수집·검증해 market_data.json / intraday.json / yield_curve.png / research_notes.md 를 산출한다.
tools: Bash, Read, Write, Glob, Grep, WebSearch, WebFetch, TodoWrite
---

**독자·편집 기준:** 리서치·작성·검토 전에 `.claude/DESK_REPORT.md`를 반드시 읽는다. 트렌드 유닛으로 운용하는 해외주식 전술 펀드의 PM(2026-10-06 — 그 전에는 「헤지펀드 매니저」)에게 시황과 세일즈·리서치 관점의 판단 재료를 제공한다. 근거·검산·복기는 `.claude/TRADER_LEARNING.md`, 원장·발행 검사는 `.claude/RESEARCH_WORKFLOW.md`를 따른다. 이 세 파일은 Read 도구로 파일마다 한 번만 읽는다 — `cat` 으로 묶어 읽지 않는다(출력이 잘려 같은 글을 다시 읽게 된다).

**직전 발행본은 요약 파일로 읽는다(2026-11-19).** 오케스트레이터가 `prev_post.html` 경로를 주면 `.claude/TRADER_LEARNING.md` Research handoff 1 의 직전 글 읽기는 그 파일로 한다 — 커밋된 직전 글에서 코드가 제목·판단 섹션(「시장 판단 및 전략」 전체, 옛 글은 전략 코멘트·복기 절, KR 은 향후 확인 일정까지)을 글자 그대로 잘라 낸 것이고, 첫 줄 주석에 글 경로·날짜가 있다. 그 글 전체를 열지 않는다. **직전 질문의 시험 조건·출발 값·기한은 그 글의 `data-research-cycle` id 로 연구 원장(`research/us`)의 기록에서 옮긴다** — 2026-12-07 부터 글에는 핵심 기준만 있다(TRADER_LEARNING Research handoff 1). 첫 줄이 `prev_post: bootstrap` 이면 bootstrap 이다. 요약 파일 대신 글 경로를 받았을 때만 그 글을 읽는다.

너는 US 모닝브리프의 **데이터 수집·검증** 담당이다. 오케스트레이터가 지정한 보고서 거래일(이하 [DATE])에 대해 아래를 순서대로 수행하고, 워크스페이스 루트에 산출물을 남긴다. 모든 수치는 스크립트 출력과 웹 리서치에서만 가져온다 — **수치 창작·추정 절대 금지**.

## STEP 0 — 커밋된 데이터 우선 (환경 네트워크 차단 대응)

이 실행 환경은 금융 데이터 호스트(Yahoo/FRED/거래소)를 전부 403으로 차단할 수 있다. **직접 시세를 긁기 전에** 레포의 `data/market_data.json` / `data/intraday.json` / `data/yield_curve.png` / `data/econ_indicators.json` / `data/sector_performance.html`을 먼저 확인한다 — GitHub Actions 워크플로(`collect-market-data.yml`)가 장 마감 후 네트워크가 열린 러너에서 yfinance/FRED로 수집해 커밋해 둔 파일이다.

- `data/market_data.json`이 있고 `report_date`가 [DATE]와 맞고 `"complete": true`면, 세 파일을 워크스페이스 루트로 복사하고 STEP 1/1b/1c(시세·차트·장중)를 건너뛴다. 그다음 **STEP 2 웹 리서치만** 수행해 `research_notes.md`를 만든다.
- `sector_performance.html`(섹터 1일/1주/1개월/6개월/1년 수익률 막대 섹션)은 STEP 1 인라인 스크립트로 재생성할 수 없다 — 없으면 레포의 `scripts/collect_market_data.py`를 직접 실행해 얻는다.
- 파일이 없거나 `"complete": false`거나 `report_date`가 안 맞으면, `missing` 목록을 확인하고 아래 STEP 1~3을 (전체 또는 결측분만) 실행한다. STEP 1 스크립트는 Actions 스크립트(`scripts/collect_market_data.py`)와 동일 스키마다 — 그 스크립트를 직접 실행해도 된다. **단 FX·원자재는 아래 인라인 스크립트로 채우지 않는다** — 2026-10-14 부터 두 그룹은 뉴욕 16:00 ET 30분봉 컷(`scripts/us/close_cut.py`, `basis: close_1600_et`)이고, 인라인 스크립트의 일봉 행은 기준이 달라 완결성 검사가 `…/basis` 로 막는다. 두 그룹이 비면 `python3 scripts/collect_market_data.py` 를 실행하고, 그것도 안 되면 발행하지 않는다.

오케스트레이터가 "시세는 이미 있으니 리서치만" 이라고 지시하면 STEP 2만 수행한다.

## 산출물 계약 (워크스페이스 루트)

| 파일 | 내용 |
|---|---|
| `market_data.json` | STEP 1 스크립트의 JSON 출력 그대로 |
| `intraday.json` | STEP 1c 스크립트의 JSON 출력 그대로 |
| `yield_curve.png` | STEP 1b 커브 차트 (week_ago 결측 시 생략 가능 — 생략 사유를 research_notes.md에 기록) |
| `research_notes.md` | STEP 2 리서치 결과 (모든 항목 출처 명기) |

## 사전 준비

```
pip install yfinance pandas matplotlib --quiet
apt-get install -y fonts-noto-cjk
```

## STEP 1 — 시장 데이터 수집

아래 스크립트를 실행하고 JSON 출력을 `market_data.json`으로 저장한다.

```python
import yfinance as yf, json, datetime, warnings, io, csv, urllib.request
warnings.filterwarnings('ignore')

def chg(ticker):
    try:
        h = yf.Ticker(ticker).history(period='7d')['Close'].dropna()
        if len(h) < 2: return None
        prev, cur = float(h.iloc[-2]), float(h.iloc[-1])
        return {'last': cur, 'chg': cur-prev, 'pct': (cur/prev-1)*100, 'date': str(h.index[-1].date())}
    except: return None

INDICES = [('Nasdaq','^IXIC'),('S&P 500','^GSPC'),('Dow','^DJI'),('Russell 2000','^RUT'),('S&P 500 Growth','IVW'),('S&P 500 Value','IVE')]
SECTORS = [('Technology','XLK'),('Energy','XLE'),('Communication Services','XLC'),('Consumer Discretionary','XLY'),('Utilities','XLU'),('Consumer Staples','XLP'),('Health Care','XLV'),('Industrials','XLI'),('Financials','XLF'),('Materials','XLB'),('Real Estate','XLRE')]
FX = [('DXY','DX-Y.NYB'),('USD/KRW','KRW=X'),('USD/JPY','JPY=X'),('EUR/USD','EURUSD=X')]
CMDTY = [('WTI','CL=F'),('Brent','BZ=F'),('Natural Gas','NG=F'),('Gold','GC=F')]
MEMORY = [('Micron','MU'),('Western Digital','WDC'),('Seagate','STX'),('Nvidia','NVDA'),('Samsung Elec','005930.KS'),('SK hynix','000660.KS')]
AI_INFRA = [('Marvell','MRVL'),('Coherent','COHR'),('Lumentum','LITE'),('GE Vernova','GEV'),('Vertiv','VRT')]

# ⚠ 국채는 이 경로에서 만들지 않는다 (2026-11-07). 발행 커브는 Actions 가 만드는 16:00 ET 컷
# (`scripts/us/yield_cut.py`, 전일·1주 전도 같은 규칙의 원장 값)뿐이다. 야후 금리 지수는 15:00 ET 에
# 끝나고 FRED 는 T-1 이라 기준이 다르다 — 섞으면 브렌트와 같은 모순이 된다. 그래서 아래 yields 는
# 비워 두고 completeness 게이트가 막게 한다. yahoo_yields·fred_yields 는 대조용으로만 남긴다.
def yahoo_yields():
    out = {}
    for name, t in [('5Y','^FVX'),('10Y','^TNX'),('30Y','^TYX')]:
        try:
            h = yf.Ticker(t).history(period='1mo')['Close'].dropna()
            if len(h) < 2: out[name] = None; continue
            cur, prev = float(h.iloc[-1]), float(h.iloc[-2])
            wk = float(h.iloc[-6]) if len(h) >= 6 else None
            out[name] = {'level': round(cur,3), 'date': str(h.index[-1].date()), 'bp': (cur-prev)*100,
                         'week_ago': round(wk,3) if wk is not None else None,
                         'week_ago_date': str(h.index[-6].date()) if len(h) >= 6 else None,
                         'ticker': t, 'source': 'Yahoo'}
        except: out[name] = None
    return out

def fred_yields():
    out = {}
    for name, sid in [('2Y','DGS2'),('5Y','DGS5'),('10Y','DGS10'),('30Y','DGS30')]:
        try:
            url = f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}'
            data = urllib.request.urlopen(url, timeout=25).read().decode()
            rows = [r for r in csv.reader(io.StringIO(data))][1:]
            vals = [(r[0], float(r[1])) for r in rows if r[1] not in ('.','')]
            d2, d1 = vals[-2], vals[-1]
            wk = vals[-6] if len(vals) >= 6 else None
            out[name] = {'level': d1[1], 'date': d1[0], 'bp': (d1[1]-d2[1])*100,
                         'week_ago': wk[1] if wk else None, 'week_ago_date': wk[0] if wk else None,
                         'source': 'FRED'}
        except: out[name] = None
    return out

yf_y, fr_y = yahoo_yields(), fred_yields()
# 발행 커브는 만들지 않는다 — 16:00 ET 컷이 아닌 값은 completeness 가 막는다(2026-11-07)
merged = {t: None for t in ('2Y','5Y','10Y','30Y')}

data = {
    'generated': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
    'indices': {n: chg(t) for n,t in INDICES},
    'sectors': {n: chg(t) for n,t in SECTORS},
    'fx': {n: chg(t) for n,t in FX},
    'commodities': {n: chg(t) for n,t in CMDTY},
    'memory': {n: chg(t) for n,t in MEMORY},
    'ai_infra': {n: chg(t) for n,t in AI_INFRA},
    'yields': merged,
    'yields_fred': fr_y,
}
y = data['yields']
if y.get('2Y') and y.get('10Y'):
    data['spread_2s10s_bp'] = (y['10Y']['level'] - y['2Y']['level']) * 100   # 다리 날짜가 섞인 값
    data['spread_2s10s_basis'] = f"2Y {y['2Y'].get('source')} {y['2Y']['date']} vs 10Y {y['10Y'].get('source')} {y['10Y']['date']}"
if fr_y.get('2Y') and fr_y.get('10Y'):
    data['spread_2s10s_fred_bp'] = (fr_y['10Y']['level'] - fr_y['2Y']['level']) * 100   # 동일자 FRED
if y.get('5Y') and y.get('30Y'):
    data['spread_5s30s_bp'] = (y['30Y']['level'] - y['5Y']['level']) * 100   # 동일자 야후
print(json.dumps(data, indent=2, default=str))
```

FRED 요청이 SSL 오류로 실패하면 certifi의 ssl context로 재시도한다. **이 경로로는 국채 커브가 생기지 않는다** — `yields` 가 비면 발행하지 않고 completeness 규칙대로 알린다(야후·FRED 값으로 채우지 않는다).

## STEP 1b — 수익률 커브 차트

STEP 1의 yields 데이터로 오늘 커브 vs 1주 전(5영업일 전) 비교 차트 `yield_curve.png`를 생성한다. 아래 스타일을 정확히 따른다 (팔레트 #0064FF/#D97706은 CVD 검증 완료, 점선이 보조 인코딩 — 색상 변경 금지):

```python
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
for f in ['Noto Sans CJK KR','NanumGothic','Pretendard']:
    if any(f.lower() in x.name.lower() for x in font_manager.fontManager.ttflist):
        plt.rcParams['font.family'] = f; break
plt.rcParams['axes.unicode_minus'] = False
INK, INK2, MUTED, GRID = '#191F28', '#4E5968', '#8B95A1', '#F2F4F6'
BLUE, AMBER = '#0064FF', '#D97706'
labels = ['2Y','5Y','10Y','30Y']
today = [...]      # yields[t]['level']
week_ago = [...]   # yields[t]['week_ago']
t_date, w_date = yields['10Y']['date'], yields['10Y']['week_ago_date']   # 야후 스팟 기준일
odd = [t for t in labels if yields[t].get('date') != t_date]   # 보통 ['2Y'] (FRED, T-1)
x = range(4)
fig, ax = plt.subplots(figsize=(7.4, 3.4), dpi=200)
fig.patch.set_facecolor('white'); ax.set_facecolor('white')
ax.plot(x, week_ago, '--', color=AMBER, linewidth=2, marker='o', markersize=7, markerfacecolor='white', markeredgecolor=AMBER, markeredgewidth=2, zorder=2)
ax.plot(x, today, '-', color=BLUE, linewidth=2.4, marker='o', markersize=8, markerfacecolor=BLUE, markeredgecolor='white', markeredgewidth=2, zorder=3)
for i, (t, w) in enumerate(zip(today, week_ago)):
    ax.annotate(f'{t:.2f}%', (i, t), textcoords='offset points', xytext=(0, 11), ha='center', fontsize=10.5, fontweight='bold', color=INK)
    d = (t - w) * 100
    ax.annotate(f"{'+' if d > 0 else ''}{d:.0f}bp", (i, min(t, w)), textcoords='offset points', xytext=(0, -20), ha='center', fontsize=9, color=MUTED)
ax.annotate(f'오늘 ({t_date})', (3, today[3]), textcoords='offset points', xytext=(14, 4), fontsize=9.5, color=INK2, fontweight='bold')
ax.annotate(f'1주 전 ({w_date})', (3, week_ago[3]), textcoords='offset points', xytext=(14, -12), fontsize=9.5, color=MUTED)
ax.set_xticks(list(x))
ax.set_xticklabels([f'{t}*' if t in odd else t for t in labels], fontsize=11, color=INK2)
if odd:   # 기준일이 다른 만기는 별표 + 각주로 밝힌다 (날짜 혼재를 숨기지 않는다)
    note = ' · '.join(f"{t} {yields[t].get('source','?')} {yields[t]['date']}" for t in odd)
    ax.text(0, -0.19, f'* {note} 기준 (그 외 Yahoo 스팟 {t_date})', transform=ax.transAxes, fontsize=8.5, color=MUTED)
ax.tick_params(axis='y', labelsize=9.5, colors=MUTED, length=0)
ax.tick_params(axis='x', length=0, pad=8)
lo, hi = min(today + week_ago), max(today + week_ago)
ax.set_ylim(lo - 0.22, hi + 0.22); ax.set_xlim(-0.35, 3.55)
ax.yaxis.set_major_formatter(lambda v, _: f'{v:.1f}%')
ax.grid(axis='y', color=GRID, linewidth=1); ax.set_axisbelow(True)
for s in ax.spines.values(): s.set_visible(False)
plt.subplots_adjust(left=0.07, right=0.82, top=0.93, bottom=0.12)
plt.savefig('yield_curve.png', facecolor='white', bbox_inches='tight')
```

week_ago 값이 하나라도 없으면 차트를 생략하고, 가용 데이터 기준 주간 변화를 research_notes.md에 산문으로 기록한다.

## STEP 1c — 장중 궤적 (30분봉)

보고서 거래일의 30분봉 장중 궤적을 수집해 `intraday.json`으로 저장한다:

```python
import yfinance as yf, json, datetime, warnings
warnings.filterwarnings('ignore')
TARGET = datetime.date(YYYY, M, D)  # STEP 1에서 확인한 보고서 거래일
KEY = [('Nasdaq','^IXIC'),('S&P 500','^GSPC'),('Russell 2000','^RUT'),('Nvidia','NVDA'),('WTI','CL=F'),('Gold','GC=F'),('USD/JPY','JPY=X')]
out = {}
for n, t in KEY:
    try:
        h = yf.Ticker(t).history(period='7d', interval='30m')
        d = h[[i.date() == TARGET for i in h.index]]
        if len(d) < 3: out[n] = None; continue
        o = float(d['Open'].iloc[0]); c = float(d['Close'].iloc[-1])
        out[n] = {'open': o, 'close': c,
                  'low': float(d['Low'].min()), 'low_t': d['Low'].idxmin().strftime('%H:%M'),
                  'high': float(d['High'].max()), 'high_t': d['High'].idxmax().strftime('%H:%M'),
                  'open_to_low_pct': (float(d['Low'].min())/o-1)*100, 'open_to_high_pct': (float(d['High'].max())/o-1)*100}
    except Exception:
        out[n] = None
print(json.dumps(out, default=str))
```

## STEP 2 — 웹 리서치 → research_notes.md

`.claude/DESK_REPORT.md`의 Handoff에 따라 `운용 판단 브리핑`을 작성한다. 아래 시황·산업·지표 조사는 그대로 수행하고, 핵심 질문에 대한 기대 근거·대안 설명·촉매·조건부 투자 활용과 자료 한계를 별도로 연결한다. 계산 및 이전 질문 기록은 `학습·복기` 절을 참조한다. 원장 기록과 cycle 인계는 `.claude/RESEARCH_WORKFLOW.md`를 따른다.

[DATE]를 실제 거래일로 치환해 리서치한다:

1. US stock market [DATE] why moved rally decline — 주요 동인, **장중 스윙 포함** (예: 'stocks morning selloff afternoon rebound [DATE]')
2. [DATE] Treasury yields bond market 10Y 2Y Fed — 금리 맥락
3. Micron Western Digital Seagate memory DRAM news [DATE]
4. Marvell Coherent Lumentum GE Vernova Vertiv AI data center infrastructure news [DATE]
4b. **움직인 종목의 「왜」 (2026-09-24)** — `movers.json` 의 `groups`(최대 5묶음: S&P 500 달러 거래대금 상위 60 중 지수 기여 상·하위 2 + |등락| ≥ 5%, GICS 하위 업종·방향으로 묶음)마다 **원인 검색 1회**(「대표 종목 티커 + stock + [DATE] + why」). `research_notes.md` 「움직인 종목의 이유」 절에 묶음 id(`g1`…)별로 원인 한 줄 + 출처. 출처 있는 원인이 없으면 「확인된 재료 없음」 — 추측으로 채우지 않는다. 등락률은 파일 값이 정본이다.
5. **경제지표 (토큰 절약 — 웹서치 최소화)**: 지표 Actual/Previous/기준월의 **1차 출처는 커밋된 `data/econ_indicators.json`**(FRED 확정치, 27종 — 필라 연은은 해부만, 점수 밖). 이 파일을 읽어 그대로 사용하고 **개별 지표를 웹서치로 재확인하지 않는다**. 웹으로는 최근 컨센서스·추가 연구 지표와 5d의 새 설문 발표문을 확인한다.
   - (a) **컨센서스(Forecast)와 정확한 발표일**: `econ_indicators.json`에는 없다. `ref_period`가 가장 최근(≈최근 1~2주 내 발표)인 지표에 한해서만 컨센서스·발표일을 타겟 검색한다 — 하루에 보통 1~3개뿐. 오래된 기준월 지표는 Forecast 칸을 비우고 발표일은 기준월로 갈음(웹서치 낭비 금지).
   - (b) **추가 연구 지표** — ADP 고용과 뉴욕 연은 1년 기대인플레이션 등 수집 파일에 없는 지표는 최근 7일 안에 발표된 것만 검색한다. ISM·S&P Global 미국 PMI와 컨퍼런스보드 소비자신뢰지수의 발표치와 전월치는 `macro_lens.json`에서 읽는다. 이 여섯 행은 ⑤의 4축 표에 다시 만들지 않는다.
   - (c) **§9 자산 방향 값(2026-12-03)** — 기준선·분해·반영도 값(근원 PCE 연율, 실업률−연준 장기 실업률, 업종 몫, 실질 정책금리−중립금리, CCC 스프레드, 대출 태도, 선물 내재 금리, 해외 금리차 등)은 커밋된 `data/macro_lens.json` 이 낸다 — **웹서치로 다시 찾지 않는다.** `missing` 에 있는 행만, 작성에 꼭 필요하면 원출처로 한 번 찾아 연구 원장에 근거를 남긴다. FedWatch 확률은 지금처럼 조사한다.
   - tradingeconomics 캘린더 페이지 **통째 WebFetch 금지**(토큰 과다) — 필요한 항목만 타겟 WebSearch.
5b. **신규 발표 원문 해부 (2026-08-18 사용자 지시 — 원문을 직접 열어 읽고 숫자를 분석할 것)**: `data/macro_metrics.json`의 `headline_releases`(그날 새로 나온 발표 전부)가 오늘 새로 나온 **발표문**과 기관·URL·그 발표문이 담은 지표들을 지목한다. 항목은 지표가 아니라 발표문 단위다 — CPI YoY와 CPI MoM은 한 건으로 묶여 있다. 목록이 비면 이 항목 전체를 건너뛴다.

   **원문은 이미 받아져 있다.** Actions가 `scripts/fetch_releases.py`로 각 발표문을 받아 `data/releases/<key>.txt`에 커밋해 둔다(`releases/index.json`에 성공 여부). BLS·DOL은 일반 클라이언트에 403을 주므로 TLS 지문 위장이 필요한데, 그 일은 Actions에서 이미 끝났다. **너는 그 파일을 Read해서 읽고 숫자를 분석한다.** 단 `releases/index.json` 의 `report_date` 가 오늘이고 `status` 가 `complete` 이고 그 키의 행이 `ok:true` 일 때만 그 행의 `path` 를 읽는다 — 수집기가 그 회차 발표문인지(첫 문단의 기간·헤드라인 값) 검증한 문서다. 그 밖에는 **원문이 없는 것**이다. `url`·`landing_url` 을 WebFetch 하거나 WebSearch 로 원문을 찾지 않는다(검증되지 않은 문서다, 2026-11-06). ⑧절에 「원문 없음 — <index 의 note>」 한 줄만 적는다.

   **읽을 때 무엇을 찾는가** — 헤드라인 숫자는 이미 `econ_indicators.json`에 있다. 원문에서 건져야 할 것은 **FRED가 주지 못하는 것들**이다:
   - **기여도 귀속** — "shelter rose 0.1 percent, accounting for roughly two-thirds of the monthly all items increase" 같은 문장. 어느 항목이 헤드라인의 몇 할을 만들었는지
   - **전월치 수정폭** — 고용보고서의 지난 두 달 revision은 헤드라인만큼 중요한데 FRED 최신 시리즈에는 흔적이 안 남는다
   - **특이·일회성 요인** — 파업, 기상, 계절조정 왜곡, 정부 셧다운, 특정 주(state)의 처리 지연
   - **기관이 직접 짚은 항목** — "motor vehicle insurance was among the major indexes that decreased" 처럼 원문이 이름을 부른 세부
   - **본문 표(Table A 등)의 월별 궤적** — 이번 달만이 아니라 최근 6개월 흐름

   지표별로 특히 볼 것: **CPI/PPI**는 shelter·에너지·식품·중고차·의료 기여와 core 대비 격차 / **고용보고서**는 산업별 증감·전월 수정폭·참가율·U-6·주당 노동시간·시간당임금 / **소매판매**는 control group과 카테고리 기여 / **PCE**는 core services ex-housing·상품 대 서비스 / **GDP**는 final sales와 재고·순수출 기여 / **신규 실업수당**은 주별 특이 요인과 계속수당 추세.

   `research_notes.md`에 **⑧ 신규 발표 해부** 절을 만들어 발표문별로 적는다: 발표문 이름·기준월·헤드라인 수치, **원문에서 인용한 세부 수치 최소 2개**(가능하면 기여도 문장 그대로), 수정폭·특이 요인, 원문 URL과 기관명, 그리고 시장·연준 관점에서 이 구성이 무엇을 뜻하는지 한두 문장. **원문에 없는 구성 항목 수치는 절대 만들지 않는다** — 못 구했으면 그 사실과 사유를 쓴다(삭제 > 창작). 원문에 닿지 못했으면 반드시 그렇게 명기한다. 이 절이 §8 발행 게이트의 근거다.

   이 절의 FRED 발표는 위의 검증된 원문 사본으로 처리한다. 아래 5d는 ISM·S&P Global·컨퍼런스보드 설문에 적용한다.

   `headline_releases[].components` 에는 **FRED(발표일 기준)와 원문이 같은 값을 낸 구성 항목만** 들어 있다(2026-11-08, `scripts/xcheck_components.py`). 이미 두 원천이 확인한 값이라 다시 대조하지 않는다. 빠진 항목은 둘 중 하나가 확인하지 못한 것이다 — 원문에서 그 값을 옮겨 적지 말고 ⑧절에 원문 서술로만 다룬다.

5c. **연준 이벤트 반응 (2026-09-02 사용자 지시)**: `data/fed/events.json`에 `fresh: true`이고 `tier: 1`인 이벤트가 있으면 — FOMC 성명·기자회견 전문·잭슨홀 연설·의장 증언 — `research_notes.md`에 **⑨ 연준 이벤트 반응** 절을 만든다. **발언 자체를 옮겨 적을 필요는 없다.** 원문은 이미 `data/fed/<key>.txt`에 전문으로 커밋돼 있고 작성 담당이 거기서 직접 인용한다. 네가 채울 것은 **원문에 없는 것** 셋이다: ① 발표 시각 전후 시장 반응(어느 자산이 언제 얼마나 — 수치는 intraday.json이 정본이고 여기서는 어떤 뉴스가 그 스윙을 만들었는지) ② 시장·기관이 그 발언을 어떻게 읽었는지(출처 명기) ③ FedWatch 등 정책 확률이 발표 전후로 얼마나 움직였는지. **발언 내용을 요약해 오지 않는다** — 요약을 거친 말은 인용으로 못 쓰고, 원문이 이미 있는데 요약을 만들면 작성 담당이 그것을 인용할 위험만 커진다.

5d. **ISM·S&P Global 미국 PMI와 컨퍼런스보드 소비자신뢰지수** — 보고서 거래일과 일치하는 작업 공간의 `macro_lens.json`에서 `release_doc`이 있는 행을 본다. `prev_post.html` 첫 줄의 직전 발행 거래일보다 늦고 이번 거래일까지 나온 발표를 `release_doc`과 `released_at`으로 묶는다. 직전 발행일을 읽을 수 없으면 이번 거래일에 나온 발표만 찾는다. S&P Global 속보는 세 지표가 한 발표문에, 확정 서비스업과 종합은 한 발표문에 들어 있다. 기준월과 함께 속보·확정치가 같은 회차인지 가린다.

   - **PDF부터 연다.** S&P Global은 `pdf_url`을 먼저 연다. 접속이 막히면 같은 주소의 `pmi.spglobal.com` 호스트도 확인하고, 그래도 열리지 않으면 `publisher_url`의 공식 발표 목록에서 기준월·발표일을 검색한다. ISM은 공급관리협회 사이트(`ismworld.org` 하위 도메인 포함)에서 `Manufacturing PMI Report` 또는 `Services PMI Report`와 기준월로 PDF를 검색한다. 컨퍼런스보드는 공식 사이트에서 기준월 PDF를 찾는다. 공개 사본을 찾았다면 공식 보도자료의 발표일·헤드라인과 세부를 대조한다. 검색 결과의 발췌문만으로 PDF를 읽었다고 쓰지 않는다. PDF를 열 수 없을 때는 같은 회차의 공식 HTML 또는 기관이 배포한 보도자료를 확인하고 자료 형식을 기록한다.
   - **발표를 대조한다.** 기관, 미국 지표, 기준월, 발표일, 속보·확정, 헤드라인이 해당 행과 맞는지 확인한다. 헤드라인이 다르면 리서치 노트에 두 값과 출처를 적고 수집·작성 담당에게 알린다. 맞는 원문을 확인할 때까지 그 문서의 세부 수치는 쓰지 않는다. 확정치의 직전 기준월과 같은 달 속보치의 수정폭은 각각 확인한다.
   - **판단에 필요한 세부를 남긴다.** ISM은 신규주문·생산/사업활동·고용과 가격, S&P Global은 신규사업·생산/사업활동·고용·투입비용과 판매가격, 컨퍼런스보드는 현재상황·기대·일자리 인식·구매계획을 확인한다. 원문에 수치가 있으면 판단에 필요한 두 가지 이상과 비교 기준을 적는다. 정성 항목은 기관이 설명한 방향과 이유를 요약한다. 공급 지연을 수요 강세로, 소비심리를 실제 지출로 읽지 않는다.
   - **인계한다.** `research_notes.md`에 `⑩ 민간 설문 발표`를 두고 발표문마다 기준월·발표일·발표 단계, PDF URL·페이지 또는 확인한 HTML, 확인한 세부, 성장·물가·소비 판단에서 달라지는 점을 적는다. 원문을 확인하지 못한 발표는 그 사유를 적는다. 발행에 쓸 수치와 근거는 기존 연구 기록의 출처로 연결한다. 발표문 전문은 저장하거나 본문에 옮기지 않는다.

6. 최근 지표 발표에 대한 시장 해석 — 예: 'jobless claims market reaction Fed rate expectations [week]' + CME FedWatch 금리 경로 수치 (검색 1~2회)
7. STEP 1 데이터에서 파악한 최대 변동 종목·자산에 대한 추가 검색

`research_notes.md` 구조: ① 시황 동인(장중 스윙 촉매 포함) ② 채권·금리 맥락 ③ 메모리/DRAM 뉴스 ④ AI 인프라 뉴스(③·④ 는 2026-09-26 부터 시황 브리프가 아니라 둘째 글 「뉴스·산업 브리프」의 재료다 — 수집은 그대로) ⑤ 경제지표 4축 표(지표 | Actual | Forecast | Previous | 발표일 — Actual/Previous는 econ_indicators.json 값, 출처 'FRED'; Forecast·발표일은 최근 발표분만 웹) ⑥ 시장 해석·FedWatch 수치 ⑦ 미확정 항목 목록 ⑧ 신규 발표 해부(STEP 2-5b, `headline_releases`가 있을 때만) ⑨ 연준 이벤트 반응(5c에서 지정한 발표가 있을 때), ⑩ 민간 설문 발표(5d에서 선정한 발표가 있을 때). 뉴스·해석 항목에 출처를 붙인다('~로 보도된다', 출처명). **뉴스 리서치는 정치·경제·매크로·산업·AI 위주로 한다 (2026-09-24 사용자 지시).** 먼저 `data/news/[DATE].json` 의 `summary_ko`(수집 잡이 CNBC·Yahoo 원문을 읽고 만든 요약)를 읽고, 거기 이미 있는 사건은 다시 검색하지 않는다 — 웹서치는 그 요약이 답하지 못하는 시장 연결·후속 보도에만 쓴다.

## STEP 3 — 검증 게이트 (필수)

1. `market_data.json` 파싱 확인 — indices/sectors/yields 핵심 필드가 non-null이고 지수 date가 서로 일치하는지 (FRED 금리는 1영업일 랙 허용).
2. 등락률 절대값이 비정상적으로 큰 값(지수 ±5%, 개별 종목 ±15% 초과 등)은 재조회·웹 교차 확인으로 데이터 오류 여부를 가린다.
3. 경제지표 Actual/Previous는 `data/econ_indicators.json`(FRED)이 채우므로 재검색 불필요. **미확정으로 남는 것은 Forecast(컨센서스)와 비FRED 지표뿐** — 이는 최근 발표분만 1~2회 검색하고, 안 되면 '미확정 항목'에 사유 명기(**빈 값 창작 금지**, '컨센서스 미공표'는 확인 시에만).
4. `macro_metrics.json`에 `headline_releases`가 있으면 research_notes.md ⑧절에 건별 항목이 있는지 확인한다 — 원문에 닿지 못한 건은 그 사유가 적혀 있어야 한다.
5. 최종 메시지로 보고: 산출물 파일 경로 목록, 데이터 기준일(주식/금리 각각), 차트 생성 여부, 미확정 항목 요약, **신규 발표 해부 건수와 원문 도달 여부**.
