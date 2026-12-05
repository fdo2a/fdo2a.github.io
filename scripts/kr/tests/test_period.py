import pytest

from kr.period import finalize, session_from, upsert_session

MARKET = {"report_date": "2026-08-21",
          "indices": {"KOSPI": {"close": 6912.95, "change_pct": 0.88},
                      "KOSDAQ": {"close": 801.94, "change_pct": -4.63}}}

FLOWS = {"KOSPI": {"rows": [{"date": "2026-08-21", "foreign": -1760,
                             "institution": 2481, "individual": -11652},
                            {"date": "2026-08-20", "foreign": 17068,
                             "institution": -4895, "individual": -22712}],
                   "flows_provisional": False},
         "KOSDAQ": {"rows": [{"date": "2026-08-21", "foreign": 100,
                              "institution": -50, "individual": -50}],
                    "flows_provisional": False}}

INDUSTRY = [{"name": "생명보험", "change_pct": 8.88, "breadth": 0.25, "leading": True},
            {"name": "손해보험", "change_pct": 4.8, "breadth": 0.5, "leading": False}]

TOPVAL = [{"label": "삼성전자", "kind": "stock", "value": 7682302},
          {"label": "SK하이닉스", "kind": "stock", "value": 7384023}]


def _agg():
    return {"span": "weekly", "key": "2026-W34", "sessions": {}}


def test_session_from_collects_one_days_contribution():
    s = session_from(MARKET, FLOWS, INDUSTRY, TOPVAL)
    assert s["date"] == "2026-08-21"
    assert s["flows"]["KOSPI"]["foreign"] == -1760
    assert s["top_value"]["삼성전자"] == 7682302
    assert s["leading_industries"] == ["생명보험"]


def test_session_from_drops_provisional_flows():
    f = {"KOSPI": {"rows": [{"date": "2026-08-21", "foreign": 1, "institution": 2,
                             "individual": 3}], "flows_provisional": True},
         "KOSDAQ": {"rows": [], "flows_provisional": True}}
    s = session_from(MARKET, f, INDUSTRY, TOPVAL)
    assert s["flows"] == {}          # 잠정치는 담지 않는다
    assert s["flows_note"] == "잠정치 제외"


def test_session_from_backfills_older_confirmed_flow_rows():
    # kr_flows.json 은 10일치를 들고 있다 — 지난 날짜도 같이 회수해 주간을 자가치유시킨다
    s = session_from(MARKET, FLOWS, INDUSTRY, TOPVAL)
    assert "2026-08-20" in s["extra_flow_dates"]
    assert s["extra_flows"]["2026-08-20"]["KOSPI"]["foreign"] == 17068


def test_upsert_replaces_same_date_instead_of_double_counting():
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-21", "flows": {"KOSPI": {"foreign": 100}}})
    a = upsert_session(a, {"date": "2026-08-21", "flows": {"KOSPI": {"foreign": 200}}})
    assert len(a["sessions"]) == 1
    assert a["sessions"]["2026-08-21"]["flows"]["KOSPI"]["foreign"] == 200


def test_finalize_sums_flows_over_confirmed_sessions_only():
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-20",
                           "flows": {"KOSPI": {"foreign": 10, "institution": 1,
                                               "individual": -11}}})
    a = upsert_session(a, {"date": "2026-08-21",
                           "flows": {"KOSPI": {"foreign": -4, "institution": 2,
                                               "individual": 2}}})
    a = upsert_session(a, {"date": "2026-08-19", "flows": {}})   # 잠정치라 비었던 날
    r = finalize(a, {})
    assert r["flows"]["KOSPI"]["foreign"] == 6
    assert r["flows_sessions"] == 2       # 3일이 아니라 2일 — 확정치만 센다
    assert r["sessions"] == 3


def test_finalize_computes_index_returns_from_dated_closes():
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-21", "flows": {}})
    closes = {"KOSPI": [("2026-08-14", 6000.0), ("2026-08-21", 6900.0)]}
    r = finalize(a, closes)
    assert r["indices"]["KOSPI"]["pct"] == pytest.approx(15.0)


def test_finalize_ranks_industries_by_mean_change():
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-20", "flows": {},
                           "industry": {"생명보험": 2.0, "손해보험": 6.0}})
    a = upsert_session(a, {"date": "2026-08-21", "flows": {},
                           "industry": {"생명보험": 8.0, "손해보험": 0.0}})
    r = finalize(a, {})
    assert r["industry"]["생명보험"]["pct"] == pytest.approx(5.0)
    assert r["industry"]["생명보험"]["rank"] == 1


def test_finalize_sums_top_value_across_sessions():
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-20", "flows": {}, "top_value": {"삼성전자": 100}})
    a = upsert_session(a, {"date": "2026-08-21", "flows": {},
                           "top_value": {"삼성전자": 50, "SK하이닉스": 300}})
    r = finalize(a, {})
    # 매일 「상위 10」 목록에 든 날만 더한 값이다 — 든 날 수를 함께 내고, 모든 날 든 이름만 full(2026-12-05 W49 보류).
    assert r["top_value_days"] == 2
    assert r["top_value"][0] == {"name": "삼성전자", "value": 150, "sessions": 2, "full": True}
    assert r["top_value"][1] == {"name": "SK하이닉스", "value": 300, "sessions": 1, "full": False}


def test_finalize_top_value_full_rows_first_then_partial():
    """2일치 합이 5일치 합 사이에 끼어 순위처럼 읽히던 W49 결함 — 모든 날 든 이름(정확한 한 주 합)이 먼저,
    일부 날만 든 이름은 그 뒤에 둔다. 모든 날 든 무리는 금액 순, 나머지는 든 날이 많은 순·같으면 이름순 —
    일부 날 합의 크기가 행 순서로 드러나지 않게 한다(2026-12-05 codex 구현 검토 3회차 제안)."""
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-19", "flows": {}, "top_value": {"A": 10, "E": 20, "B": 900, "D": 700}})
    a = upsert_session(a, {"date": "2026-08-20", "flows": {}, "top_value": {"A": 10, "E": 20, "C": 5}})
    a = upsert_session(a, {"date": "2026-08-21", "flows": {}, "top_value": {"A": 10, "E": 20, "C": 5}})
    r = finalize(a, {})
    assert [x["name"] for x in r["top_value"]] == ["E", "A", "C", "B", "D"]
    assert [x["full"] for x in r["top_value"]] == [True, True, False, False, False]
    assert [x["sessions"] for x in r["top_value"]] == [3, 3, 2, 1, 1]


def test_finalize_top_value_missing_list_day_means_no_full_row():
    """목록이 빠진 날이 있으면 어느 이름도 한 주 합이 아니다 — full 의 분모는 세션 수(W37: 5일 중 3일만 목록,
    2026-12-05 codex 구현 검토). `top_value_days` 는 목록이 있는 날 수로 따로 낸다(캡션의 「M일 중 N일」)."""
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-20", "flows": {}, "top_value": {}})
    a = upsert_session(a, {"date": "2026-08-21", "flows": {}, "top_value": {"A": 10}})
    r = finalize(a, {})
    assert r["sessions"] == 2
    assert r["top_value_days"] == 1
    assert r["top_value"] == [{"name": "A", "value": 10, "sessions": 1, "full": False}]


def test_finalize_top_value_w37_has_no_full_row():
    """실제 W37 세션 원장(5세션 중 목록 3일)으로 — 3일 모두 든 이름도 full 이 아니다."""
    import json, os
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, '..', '..', '..', 'kr', 'data', 'weekly', '2026-W37.json')
    with open(path, encoding='utf-8') as fh:
        old = json.load(fh)
    r = finalize({'span': 'weekly', 'key': '2026-W37', 'sessions': old['_sessions']}, {})
    assert r["sessions"] == 5 and r["top_value_days"] == 3
    assert r["top_value"] and not any(x["full"] for x in r["top_value"])
    assert max(x["sessions"] for x in r["top_value"]) == 3


def test_finalize_sets_boundaries_from_session_dates():
    a = _agg()
    for d in ("2026-08-21", "2026-08-17", "2026-08-19"):
        a = upsert_session(a, {"date": d, "flows": {}})
    r = finalize(a, {})
    assert r["start_date"] == "2026-08-17"
    assert r["end_date"] == "2026-08-21"


def test_leading_industries_are_capped_and_ranked():
    """leading 은 그날 절반에 붙는 플래그라 상위만 남긴다 — 실측 60행 중 30행이 true."""
    rows = [{"name": f"업종{i}", "change_pct": float(i), "leading": True}
            for i in range(10)]
    rows += [{"name": "안주도", "change_pct": 99.0, "leading": False}]
    s = session_from(MARKET, FLOWS, rows, TOPVAL)
    assert s["leading_industries"] == ["업종9", "업종8", "업종7", "업종6", "업종5"]
    assert "안주도" not in s["leading_industries"]


def test_partial_market_day_is_not_counted_as_fully_confirmed():
    """코스피만 확정된 날을 「확정 하루」로 세면 두 합계가 다른 일수 위에 얹힌다."""
    a = _agg()
    a = upsert_session(a, {"date": "2026-08-20",
                           "flows": {"KOSPI": {"foreign": 10},
                                     "KOSDAQ": {"foreign": 5}}})
    a = upsert_session(a, {"date": "2026-08-21", "flows": {"KOSPI": {"foreign": 3}}})
    r = finalize(a, {})
    assert r["flows_sessions"] == 1                       # 둘 다 확정된 날만
    assert r["flows_sessions_by_market"] == {"KOSPI": 2, "KOSDAQ": 1}
    assert any("시장별 확정 일수가 다르다" in m for m in r["missing"])


def test_finalize_top_value_bundle_never_full():
    """ETF 묶음(테마·단일종목 레버리지/인버스)은 날마다 묶인 상품이 달라(W49 반도체 테마 ETF 12/1 29종·12/3 28종)
    모든 날 나와도 한 주 합이 아니다 — full 이 아니고 bundle 로 표시한다(2026-12-05 codex 구현 검토 2회차)."""
    a = _agg()
    for d in ("2026-08-20", "2026-08-21"):
        a = upsert_session(a, {"date": d, "flows": {}, "top_value": {
            "반도체 테마 ETF": 500, "SK하이닉스 레버리지": 300, "반도체 테마 ETF (인버스)": 100, "삼성전자": 50}})
    r = finalize(a, {})
    rows = {x["name"]: x for x in r["top_value"]}
    assert rows["삼성전자"]["full"] is True and "bundle" not in rows["삼성전자"]
    for n in ("반도체 테마 ETF", "SK하이닉스 레버리지", "반도체 테마 ETF (인버스)"):
        assert rows[n]["full"] is False and rows[n]["bundle"] is True and rows[n]["sessions"] == 2
    assert r["top_value"][0]["name"] == "삼성전자"
