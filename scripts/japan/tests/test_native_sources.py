import pytest

from scripts.japan import native_sources as S


def test_kabutan_reads_timestamp_and_body_from_the_same_article():
    url = "https://s.kabutan.jp/news/n202612070356/"
    html = f"""
    <script type="application/ld+json">{{"@type":"NewsArticle",
      "mainEntityOfPage":"{url}","headline":"企業決算","datePublished":"2026-12-07T10:23:43+09:00"}}</script>
    <meta property="article:published_time" content="2026-12-07T20:00:00+09:00">
    <article><div class="news-body"><p>{'企業は株式の取得枠を設定した。' * 20}</p></div></article>
    <aside>別の記事の推薦文</aside>
    """
    title, published, body = S.article(url, html)
    assert title == "企業決算"
    assert published == "2026-12-07T10:23:43+09:00"
    assert "推薦" not in body
    with pytest.raises(S.Invalid):
        S.article(url, html.replace('class="news-body"', 'class="recommendation"'))


def test_official_release_must_match_the_document_date():
    assert S.document_has_date("令和8(2026)年12月7日", "2026-12-07")
    assert S.document_has_date("2026 年 12 月４日", "2026-12-04")
    assert S.document_has_date("1\n\n２０２６年１１月２日", "2026-11-02")
    assert not S.document_has_date("2026 年 12 月１４日", "2026-12-04")


def test_cabinet_release_candidate_uses_pinned_local_reporting():
    entry = {"title": "景気動向一致指数、10月は前月比0.4ポイント上昇",
             "url": "https://finance.yahoo.co.jp/news/detail/67b390350272870cf8e849081c2cdafa611614b5"}
    assert S.cabinet_candidate({"report_date": "2026-12-07", "items": [entry]}, "2026-12-07") == {
        "news_url": entry["url"], "official_url": "https://www.esri.cao.go.jp/jp/stat/di/202610psummary.pdf",
        "official_title": "内閣府 景気動向指数 10月分速報", "official_published": "2026-12-07T14:00:00+09:00",
    }
    with pytest.raises(S.Invalid):
        S.cabinet_candidate({"report_date": "2026-12-07", "items": [entry]}, "2026-12-08")


def test_gdp_selection_uses_matching_article_calendar_and_official_result():
    day = "2026-12-08"
    news = {"report_date": day, "items": [
        {"title": "ＧＤＰ1次速報、7─9月期", "url": "https://finance.yahoo.co.jp/news/detail/old"},
        {"title": "ＧＤＰ2次速報、7─9月期は年率0.8％減に下方修正",
         "url": "https://finance.yahoo.co.jp/news/detail/new"},
    ]}
    events = [{"date": day, "kind": "release", "cov": "gdp", "time_jst": "08:50",
               "name_ko": "GDP 2차 속보(7-9월기)"}]
    assert S.gdp_candidate(news, day, []) is None
    spec = S.gdp_candidate(news, day, events)
    assert spec["news_url"].endswith("/new") and spec["official_published"] == f"{day}T08:50:00+09:00"
    html = """<h2>最新の四半期別GDP速報</h2>
    <h3>2026年7-9月期・2次速報（2026（令和8）年12月8日公表）</h3>
    <h2>主要統計データ（※実質の実額は2020暦年連鎖価格）</h2>
    <h3>四半期GDP成長率</h3><p>2026年7-9月期(前期比)</p>
    <div><p class="sna_main_data_number">実質 <span>-0.2%</span></p></div>"""
    source = S._official_text(spec, html)
    assert "実質 -0.2%" in source and S.document_has_date(source, day)
    older_growth = (html.split("<h2>主要統計データ", 1)[1].replace("-0.2%", "0.0%"))
    assert S._official_text(spec, "<h2>主要統計データ" + older_growth + html) == source
    for stale in (html.replace("12月8日", "12月7日"), html.replace("2次速報", "1次速報"),
                  html.replace("(前期比)", "(前年比)"), html.replace("-0.2%", "-")):
        assert S._official_text(spec, stale) is None


def test_unverified_gdp_document_keeps_existing_market_source(monkeypatch):
    day = "2026-12-08"
    news = {"report_date": day, "items": [
        {"title": "ＧＤＰ2次速報、7─9月期", "url": "https://finance.yahoo.co.jp/news/detail/gdp"},
        {"category": "market", "title": "日経平均は反発", "url": "https://finance.yahoo.co.jp/news/detail/close"},
    ]}
    snapshot = {"prev_session": "2026-12-07", "indices": {"nikkei": {"value": 60012.33}},
                "calendar": {"today": [{"date": day, "kind": "release", "cov": "gdp", "time_jst": "08:50",
                                        "name_ko": "GDP 2차 속보(7-9월기)"}]}}

    def fetch_candidate(spec, session):
        if spec["official_url"] == S.GDP_MENU:
            raise S.Invalid("stale GDP page")
        return spec

    monkeypatch.setattr(S, "collect", fetch_candidate)
    assert S.collect_daily(news, snapshot, day)["news_url"].endswith("/close")


def test_company_candidate_matches_issuer_subject_and_cutoff():
    page = """
    <p>全3件</p><table>
    <tr><td class="kjTime">17:00</td><td class="kjCode">90080</td><td class="kjName">京王</td>
    <td class="kjTitle"><a href="140120261203591201.pdf">業績予想の修正</a></td></tr>
    <tr><td class="kjTime">15:30</td><td class="kjCode">90080</td><td class="kjName">京王</td>
    <td class="kjTitle"><a href="140120261203591200.pdf">通期業績予想の修正</a></td></tr>
    <tr><td class="kjTime">15:30</td><td class="kjCode">90010</td><td class="kjName">東武</td>
    <td class="kjTitle"><a href="140120261203591202.pdf">通期業績予想の修正</a></td></tr>
    </table>
    """
    entry = {"category": "industry", "title": "京王電鉄、今期営業利益予想を下方修正 ホテル収入減",
             "url": "https://finance.yahoo.co.jp/news/detail/x"}
    selected = S.company_candidate({"report_date": "2026-12-04", "items": [entry]},
                                   "2026-12-04", None, fetch=lambda *_: page)
    assert selected["official_url"].endswith("/90080/140120261203591200.pdf")
    assert selected["official_published"] == "2026-12-04T15:30:00+09:00"


def test_nikkei_summary_verifies_the_same_close_as_the_snapshot():
    news = {"report_date": "2026-12-02", "items": [
        {"category": "market", "title": "日経平均は5日続伸", "url": "https://finance.yahoo.co.jp/news/detail/y"},
    ]}
    found = S.closing_candidate(news, "2026-12-02", 60632.73)
    page = '<h1>2026年12月2日(水)</h1><main><section class="idx-section">日経平均株価 60,632.73 +0.46%</section></main>'
    assert S.document_has_date(S._official_text(found, page), "2026-12-02")
    assert S._official_text(found | {"nikkei_close": 60632.71}, page) is None
