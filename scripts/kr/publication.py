"""작성에 필요한 한국 종목 등락 자료를 수집기와 같은 기준으로 확인한다."""
if __package__ == "kr":
    from common.movers import min_measured
else:
    from scripts.common.movers import min_measured


def ready(day, market, movers):
    if not (isinstance(market, dict) and market.get("report_date") == day
            and market.get("complete") is True and isinstance(movers, dict)
            and movers.get("report_date") == day and not movers.get("error")):
        return False
    stamp, groups = movers.get("collect"), movers.get("groups")
    if not isinstance(stamp, dict) or not isinstance(groups, list):
        return False
    checked, expected = stamp.get("checked"), stamp.get("expected")
    return (stamp.get("status") == "ok" and stamp.get("required_ok") is True
            and stamp.get("as_of") == day and not stamp.get("missing")
            and type(checked) is int and type(expected) is int and expected > 0
            and min_measured(expected) <= checked <= expected
            and stamp.get("empty") == ("has_data" if groups else "confirmed_none"))
