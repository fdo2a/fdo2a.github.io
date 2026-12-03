# Japan daily ① — 닛케이를 움직인 업종·종목 (2026-12-02)

결정 기록: `../plans/2026-12-02-일본-일간-기여도.md`(레포 밖). 이 문서는 설계 근거와 실측이다.

## 사용자 요청
- 「지금 나오고 있는걸 보면 미국에 비해 내용이 좀 빈약해보이는데 보완할 수 있는 방법이 없을까?」
- 「전체적으로 시장 상황을 일단 먼저 정리하고, 그중에서 그날 시장의 움직임에 가장 큰 영향을 준 섹터가 뭔지, 종목이 뭔지 순서로 가는게 어때?」
- 네 묶음(① 주목 업종·종목 ② 업종 기간별 막대 ③ 국채 표 + 금리 곡선 ④ 매크로 지표 표) 가운데 ① 이 이 문서다.

## 구현 중 바뀐 것 (설계 v2 → 구현)
- **종목 근거 고르기**: 설계는 「제목에 그 종목의 shortName 또는 정확한 社名」 이었다. 종목 뉴스 페이지에는 그 종목 자신의
  약칭이 없다(다른 종목의 shortName 만 있다, 12/02 실측). 대신 **기사 설명문(meta description)에 `<코드>` 꼴 표식이 있는
  기사만** 근거로 했다 — 단독 기사(「村田製作所 <6981> が４日続伸」)·묶음 기사(「*任天堂<7974> 8643 -343」) 둘 다 이 꼴이고,
  순위표·기술 신호 기사는 설명문에 코드가 없어 저절로 빠진다. 이름 글자 맞추기보다 엄격하다.
- 업종 합계는 TOPIX-17 기준 — 12/1 정보통신·서비스 110.2엔(닛케이 자체 36업종 「情報通信」 은 114.0엔으로 다르다).
## 첫 실제 수집에서 꺼짐 → 고침 (2026-12-03)
- **증상**: 12/2 글의 기여도가 꺼졌다(`contrib.ok: false` → 43종목 표본). 사유 「비중 CSV 날짜 2026-11-30 ≠ 직전 세션 2026-12-01」.
- **원인 1 — 비중 CSV 는 매일이 아니라 월말 기준으로 보인다.** Last-Modified 2026-12-01 07:05 GMT, 日付 2026/11/30. 12/2 18:33·21:42 JST, 12/3 15:16 JST 에도 그대로 11/30. 한 번 본 것이라 「매달 한 번」은 추정이다. 「날짜 = prev」 검사로는 월말 다음 첫 세션 하루만 켜진다.
- **원인 2 — spark 일봉이 하루씩 빠진다.** range=3mo 225종목 중 60일 가운데 약 15일에 1-2종목 일봉이 없다(12/1 3382, 11/27 9434, 11/26 7912·2503, 11/25 8591, 9/8·10/14 8306). 「종가 없음」 으로 하루 넷 중 하나는 꺼질 자리다. v8 chart(`/v8/finance/chart/<code>.T?range=3mo&interval=1d`)는 같은 날 그 일봉이 있고 응답 모양이 spark `response[0]` 과 같다.
- **고침**: 가격가중이라 I = Σ p·f/D → f_i/D = w_i(m)·I(m)/p_i(m) (m = 비중 날짜). 기여_i = w_i(m)·I(m)·(p_i(S) − p_i(prev))/p_i(m). m = prev 이면 옛 식 I_prev·w·r 과 같다. I(m) 은 공식 종가 CSV, p_i(m) 은 spark 일봉. m 과 그날 사이에 환산계수·제수·구성이 바뀌면 합계 검사(±0.5엔)가 걸러 낸다. m > prev 이거나 재료가 없으면 꺼진다(지금처럼). spark 가 빠뜨린 종목만 chart 로 하나씩 다시 받는다(최대 `REFILL_MAX` = 10, 넘으면 받지 않고 꺼진다 — 그건 일봉 빠짐이 아니라 다른 고장).
- **실측**: 12/2 를 11/30 비중·I(11/30) = 60070.75 로 굴림 → Σ **276.88 = 공식 276.88**(3382 의 12/1 일봉 2194.5 는 chart 로 채움). 상위 도쿄일렉트론 +87.0, 패스트리테일링 +69.6, 리쿠르트 +63.2, 하위 소프트뱅크그룹 −80.9. 12/1(굴리지 않음) 285.10 = 공식 그대로.
- **범위 밖 — 일어난 적 없음**: 월중 구성 종목 교체·환산계수 변경일(합계 검사가 꺼 버린다, 일어나면 그때 본다), chart 도 같은 날 빠뜨리는 경우.

## Measured facts (local, 2026-12-02 01:00-02:30 JST)
- **Weights**: `https://indexes.nikkei.co.jp/nkave/archives/file/nikkei_stock_average_weight_jp.csv` (CP932, header `日付,コード,社名,業種,セクター,ウエート`, 225 rows + 1 copyright footer row with no ウエート, weights in % with 4 decimals, sum 100.0001%). At 2026-12-02 01:56 JST its 日付 was 2026/11/30 (the prev session of 12/1). The component/weight HTML pages are behind Cloudflare (403); this CSV path is not. Same host as the official Nikkei close CSV the collector already reads (`nikkei_stock_average_daily_jp.csv`).
- **Identity**: Nikkei = Σ p·f / D. With prev-close weights w_{i,S-1} and returns r_i, Δindex = I_{S-1}·Σ w_{i,S-1}·r_i exactly while D and factors are unchanged.
- **Prices**: `https://query1.finance.yahoo.com/v7/finance/spark?symbols=<20 codes>.T&range=5d&interval=1d` (curl_cffi impersonate chrome, no crumb) — 12 calls for 225. `meta.regularMarketPrice` with `meta.regularMarketTime` = session 15:30 JST is the official close; the daily bar dated prev_session is the denominator. The 1d bar for the session itself was `null` even at 01:56 next day, and `yf.download(interval='1d')` had no 12/1 row for all 225 — so the session value must come from `regularMarketPrice`, never from the session's daily bar.
- **Check 12/1**: Σ contributions = **285.10** = official 60355.85 − 60070.75. Prices equal Yahoo!ファイナンス `/quote/<code>.T/history` closes for all 81 compared. Top: SoftBank Group +118.1 (4.73%), TDK +43.5, Ibiden +41.5; bottom: Tokyo Electron −59.7, Advantest −25.9, Sony −22.4.
- **Check 11/30** (weights dated 11/30 backed out to 11/27 via w_prev ∝ w/(1+r)): Σ = 1359.64 = official. Advantest +344.1, TEL +254.3.
- **5-minute bars are wrong for this**: last bar 15:25, misses the 15:30 closing auction; Σ = 314.70 vs 285.10 (72/81 closes differ).
- **Rate limit**: Yahoo!ファイナンス (`finance.yahoo.co.jp`, the host the Japan news collector uses) returned 500 「ご覧になろうとしているページは現在表示できません」 after ~81 requests at ~0.8 s spacing; recovered within ~40 minutes. The spark host is a different host.
- **TOPIX-17 per stock**: JPX listed-company workbook `https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx` (monthly, 日付 20261031) has `17業種コード/17業種区分` for all 225 (225/225 matched). The post's existing sector table is TOPIX-17.
- **Stock reasons**: Yahoo!ファイナンス `/quote/<code>.T/news` (Next.js flight payload; items `{headline, link, mediaName, createTime, isPaidArticle}`, ~23 items ≈ 2-3 days). Detail page has `datePublished` (JST). 12/1: SBG 「ソフトバンクＧ－大幅に4日続伸　アンソロピックの上昇続き上場初日の終値上回る」(トレーダーズ・ウェブ 09:20), Murata 「村田製が４日続伸、ＭＬＣＣ大規模増産で価格転嫁を検討と」(ウエルスアドバイザー, **paid**, 14:54), Nintendo only a roundup line 「ゲーム株の一角にも売りが優勢となる」 (フィスコ 動いた株・出来た株, with **midday price 8643 −343**, close was 8719), Sony nothing. Lists mix unrelated companies (Recruit page shows TBS/電通 items). Payload exposes `shortName` per linked stock (e.g. 信越化, イビデン).

## v2 changes (codex design review r1: #6 FAIL, #7 FAIL — both accepted; two out-of-scope proposals accepted)
- **#6 input-hash chain**: `gates.json` gains `stock_news_sha256` (sha256 of the pinned `japan/data/news/daily/stocks/<S>.json`, or `null` when absent). `publish_japan_daily.verified_inputs` compares the run-dir copy against it (absent ↔ null) exactly like `news_sha256`; `verify_head`'s `want` gains that path → HEAD blob hash must equal the record (`None` ↔ null). The file is written and committed by the collect job, so it is not in the publish manifest (same as the economic news file).
- **#7 writer/gate contract** — one definition: *contrib day* ⇔ `snap.contrib.ok is True`.
  - Groups on contrib days are built by `japan/daily_contrib.py` in the `common.movers` group shape plus `code` per member (`common.movers.group_movers` and US/KR untouched; `CM.check` must accept the extra key — verified in implementation with a test).
  - Contrib day mover paragraph: `data-cite` may point to (a) a stock-evidence row whose `code` ∈ that group's member codes, or (b) a row of the economic daily news file (market wraps explain sector-wide moves, as on 11/30). Either way **numbers come only from the snapshot** (`contrib`, `stocks`, `indices`) — the evidence-figure allowance in `daily_gate` (cite branch and the v2/B number checks) is off for mover paragraphs on contrib days. Without `data-cite` the paragraph must contain 「확인된 재료」 (covers 「확인된 재료 없음」 and 「확인된 재료는 없다」). 「지수 기여」 allowed only inside contrib-day mover paragraphs and the contrib caption.
  - Fallback day (no contrib / not ok): today's rules byte-for-byte (economic news is the only cite source, figures from cited summary allowed, literal 「확인된 재료 없음」, 「지수 기여」 banned).
  - Writer spec: input table row for the stock-evidence file + the economic-news row's 「유일한 출처」 wording changed to "fallback days"; 「움직인 종목」 section split into contrib-day and fallback-day rules with the same three conditions as the gate.
- **Caption** (out-of-scope proposal 1, accepted): print both values — 「기여 합계 285.10엔 · 공식 등락 285.10엔」 — not 「Σ = 공식」.
- **Evidence matching** (out-of-scope proposal 2, accepted): single-stock/rating items only when the headline contains the stock's own `shortName` (taken from the payload entry whose `link` is `/quote/<code>.T`) or its exact 社名 from the weight file; roundups only when the body has a line containing `<code>`/＜code＞. No loose substring of the name.
