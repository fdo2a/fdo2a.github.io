import json

import pytest

from scripts.japan import native_daily as N, native_handoff as H

DAY = "2026-12-07"
ARTICLE = "https://finance.yahoo.co.jp/news/detail/67b390350272870cf8e849081c2cdafa611614b5"
OFFICIAL = "https://www.esri.cao.go.jp/jp/stat/di/202610psummary.pdf"


def test_news_view_uses_approved_prose_and_keeps_other_collector_rows():
    raw = {"report_date": DAY, "items": [{"guid": "old", "url": ARTICLE}, {"guid": "other", "url": ARTICLE + "x"}]}
    source = {"news_url": ARTICLE, "news_title": "景気動向指数",
              "news_published": DAY + "T14:11:56+09:00", "official_url": OFFICIAL,
              "official_title": "内閣府 景気動向指数", "official_published": DAY + "T14:00:00+09:00"}
    reviewed = {"news_body": "경기동향지수는 119.2로 올랐다."}
    out = H.approved_news(DAY, raw, source, reviewed)
    assert out["items"][0]["summary_ko"] == reviewed["news_body"]
    assert out["items"][1] == raw["items"][1]
    assert [i["guid"] for i in raw["items"]] == ["old", "other"]
    with pytest.raises(N.Invalid, match="collection"):
        H.approved_news(DAY, raw, source | {"news_url": ARTICLE + "-wrong"}, reviewed)


def test_only_metadata_can_cross_the_private_model_handoff():
    source = {"news_url": ARTICLE, "news_title": "景気動向指数",
              "news_published": DAY + "T14:11:56+09:00", "news_text": "copyrighted article",
              "official_url": OFFICIAL, "official_title": "内閣府 景気動向指数",
              "official_published": DAY + "T14:00:00+09:00", "official_text": "private full copy"}
    safe = H.metadata(N.source_packet(source | {"day": DAY}, DAY))
    assert set(safe) == set(source) - {"news_text", "official_text"}
    assert "copyrighted" not in json.dumps(safe)
