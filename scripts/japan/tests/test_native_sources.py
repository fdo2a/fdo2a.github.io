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
