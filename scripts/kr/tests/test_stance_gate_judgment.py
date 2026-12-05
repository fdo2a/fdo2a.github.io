"""2026-12-04 배치(v3) — 「전략 코멘트」와 「시장 판단과 복기」를 「시장 판단 및 전략」 한 섹션으로.

정상 글은 실제 12/03 발행본을 새 구조로 옮긴 것이다(문단·숫자 그대로, fixtures/judgment). 원장 두 파일과
연구 원장 두 줄은 그 발행 커밋(8a5f981d)에서 꺼냈다. 옛 v2 대조(무효화 레벨 = 원장, 어제 판정·근거,
review 하나뿐·펼친 본문, 일정 표)가 같은 힘으로 새 섹션에 걸리는지 본다.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from common import judgment as J
from common.research_gate import check_daily
from kr.stance_gate import check, layout, numbers
from us import weight

ROOT = Path(__file__).resolve().parents[3]
FIX = Path(__file__).resolve().parent / "fixtures" / "judgment"
SCRIPT = ROOT / "scripts" / "check_kr_stance.py"
NEW = (FIX / "2026-12-03-merged.html").read_text(encoding="utf-8")
OLD = (FIX / "2026-12-03-published.html").read_text(encoding="utf-8")   # 8a5f981d 의 발행본 그대로
STANCE = json.loads((FIX / "kr_stance_next-2026-12-03.json").read_text(encoding="utf-8"))
EVAL = json.loads((FIX / "kr_stance_eval-2026-12-03.json").read_text(encoding="utf-8"))
AFTER = J.REQUIRED_FROM          # 새 섹션이 의무인 첫 거래일
BEFORE = "2026-12-03"

REVIEW = re.search(r'<p data-lede="review">.*?</p>', NEW, re.S).group(0)
INVAL = re.search(r'<p data-lede="invalidation">.*?</p>', NEW, re.S).group(0)
OLD_LEARNING = ('<section class="card"><h2>시장 판단과 복기</h2>'
                '<p>12월 2일 판단은 유효하다.</p></section>')


def _check(html, post_date=AFTER, stance=STANCE, ev=EVAL):
    return check(html, stance, ev, {}, report_date=BEFORE, post_date=post_date)


def _section(html):
    a = html.index('data-research-cycle=')
    a = html.rindex("<section", 0, a)
    return html[a:html.index("</section>", a)]


# ── 정상 경로 ─────────────────────────────────────────────

def test_merged_post_passes_stance_gate_before_and_after_cutoff():
    assert _check(NEW, AFTER) == []
    assert _check(NEW, BEFORE) == []          # 새 제목이 있으면 날짜와 상관없이 새 계약
    assert layout(NEW, BEFORE, BEFORE) == "v3"


def test_merged_post_passes_weight_lede_contract_too():
    # 두 게이트가 함께 통과할 수 있어야 한다(9/23 — 한쪽만 맞춘 계약은 발행이 막힌다)
    assert weight.check_lede(NEW, "kr", AFTER) == []


def test_merged_post_carries_every_cycle_hypothesis():
    records = [json.loads(x) for x in (FIX / "ledger-2026-12-03.jsonl").read_text(encoding="utf-8").splitlines()]
    assert check_daily(NEW, records, "kr-2026-12-03-cycle", "kr", BEFORE) == []
    ids = set(re.findall(r'data-hypothesis="([^"]+)"', _section(NEW)))
    assert ids == set(re.findall(r'data-hypothesis="([^"]+)"', OLD))


def test_merged_post_keeps_the_published_numbers():
    # 옮기기만 했다 — 새 숫자를 만들지 않았고, 옛 두 섹션의 숫자는 새 섹션에 다 있다
    assert numbers(NEW) <= numbers(OLD)
    old_two = OLD[OLD.index("<h2>전략 코멘트</h2>"):OLD.index("<h2>오늘의 장</h2>")]
    a = OLD.index('<section class="card" data-learning="daily"')
    old_two += OLD[a:OLD.index("</section>", a)]
    assert numbers(old_two) <= numbers(_section(NEW))


def test_old_ledes_are_optional_in_the_new_section():
    assert 'data-lede="event"' not in NEW and 'data-lede="gap"' not in NEW
    assert _check(NEW) == []


# ── 옛 글·옛 구조 ──────────────────────────────────────────

def test_published_old_post_unchanged_before_cutoff():
    assert _check(OLD, BEFORE) == []


def test_old_layout_after_cutoff_is_blocked():
    assert _check(OLD, AFTER) == [J.missing_message()]


def test_old_learning_section_left_in_new_post_is_blocked():
    html = NEW.replace('<section id="read-12">', OLD_LEARNING + '<section id="read-12">')
    v = _check(html)
    assert any("「시장 판단과 복기」 섹션이 남아 있다" in x for x in v)


def test_old_strategy_section_left_in_new_post_is_blocked():
    html = NEW.replace('<section id="read-12">',
                       '<section><h2>전략 코멘트</h2><p>같은 판단.</p></section><section id="read-12">')
    assert any("「전략 코멘트」 섹션이 남아 있다" in x for x in _check(html))


def test_new_section_must_follow_the_headline():
    html = NEW.replace('<section class="card" data-research-cycle=',
                       '<section><h2>오늘의 장</h2><p>딴 얘기</p></section>'
                       '<section class="card" data-research-cycle=', 1)
    assert any("헤드라인 바로 뒤" in x for x in _check(html))


# ── 옛 대조가 같은 힘으로 남는가 ───────────────────────────

def test_invalidation_level_must_match_ledger():
    bad = {**STANCE, "invalidation": {**STANCE["invalidation"], "level": 5300}}
    assert any("원장 레벨 5,300" in x for x in _check(NEW, stance=bad))


def test_invalidation_in_folded_record_is_not_accepted():
    html = NEW.replace(INVAL, "").replace("<summary>판단 기록</summary>", "<summary>판단 기록</summary>" + INVAL)
    v = _check(html)
    assert any("invalidation 문단이 독자에게 보이지 않는다" in x for x in v)
    assert any('data-lede="invalidation" 문단이 없다' in x for x in v)


def test_review_must_speak_yesterdays_verdict():
    quiet = ('<p data-lede="review">코스피가 5,518.27로 마감했다. 외국인 순매수가 이어진 날이다.</p>')
    v = _check(NEW.replace(REVIEW, quiet))
    assert any("review" in x and "「유효」" in x for x in v)


def test_review_without_basis_is_blocked():
    v = _check(NEW.replace(REVIEW, '<p data-lede="review">12월 2일 판단은 유효하고 그대로 둔다.</p>'))
    assert any("판정 근거가 없다" in x for x in v)


def test_review_missing_is_blocked():
    v = _check(NEW.replace(REVIEW, ""))
    assert any('data-lede="review" 문단이 없다' in x for x in v)


def test_review_in_folded_record_is_blocked():
    html = NEW.replace(REVIEW, "").replace("<summary>판단 기록</summary>", "<summary>판단 기록</summary>" + REVIEW)
    v = _check(html)
    assert any("review 문단이 독자에게 보이지 않는다" in x for x in v)


def test_two_reviews_are_blocked():
    html = NEW.replace(INVAL, INVAL + REVIEW)
    assert any("review 문단이 2개다" in x for x in _check(html))


def test_review_may_sit_anywhere_in_the_open_body():
    # 「섹션 첫 문단」 조건은 없다 — 머리 문단 바로 뒤로 옮겨도 통과
    html = NEW.replace(REVIEW, "").replace("<div data-topic>", REVIEW + "<div data-topic>", 1)
    assert _check(html) == []


def test_schedule_table_still_required():
    a = NEW.index('<section id="read-12">')
    html = NEW[:a] + NEW[NEW.index("</section>", a) + len("</section>"):]
    assert any("「향후 확인 일정」" in x and "없다" in x for x in _check(html))


def test_schedule_need_not_follow_the_judgment_section():
    # 일정 표는 정책·정치 촉매 뒤 제자리 — 「복기 바로 뒤」 조건은 v3 에 없다
    assert NEW.index("<h2>향후 확인 일정</h2>") - NEW.index("<h2>시장 판단 및 전략</h2>") > 20000
    assert _check(NEW) == []


def test_grade_talk_still_blocked():
    html = NEW.replace(INVAL, INVAL.replace("</p>", " 코스피 노출은 다음 세션까지 유지한다.</p>"))
    assert _check(html) != []


# ── CLI — 날짜는 글의 거래일(파일 이름), 수집 파일 report_date 가 아니다 ──

def _run(tmp_path, html, name, report_date=BEFORE, *extra):
    d = tmp_path / "data"
    d.mkdir(exist_ok=True)
    (d / "kr_stance_eval.json").write_text(json.dumps(EVAL, ensure_ascii=False))
    for n in ("kr_top_value.json", "kr_index_etf.json"):
        (d / n).write_text("[]")
    (d / "kr_market_data.json").write_text(json.dumps({"report_date": report_date}))
    nxt = {**STANCE, "date": report_date}
    (tmp_path / "next.json").write_text(json.dumps(nxt, ensure_ascii=False))
    post = tmp_path / name
    post.write_text(html)
    r = subprocess.run([sys.executable, str(SCRIPT), "--html", str(post), "--datadir", str(d),
                        "--next", str(tmp_path / "next.json"), *extra], capture_output=True, text=True)
    return r.returncode, r.stdout


def test_cli_picks_the_contract_from_the_file_name(tmp_path):
    # 옛 글 재검사: 수집 파일은 뒤 날짜로 덮였어도 파일 이름의 12/03 이 옛 계약을 고른다
    code, out = _run(tmp_path, OLD, "2026-12-03.html", AFTER)
    assert code == 0, out
    code, out = _run(tmp_path, OLD, "2026-12-03.html", BEFORE)
    assert code == 0, out
    code, out = _run(tmp_path, OLD, f"kr_brief_{AFTER}.html", BEFORE)
    assert code == 1 and "「시장 판단 및 전략」 섹션이 없다" in out


def test_cli_dateless_name_never_uses_collection_date(tmp_path):
    # 이름에 날짜가 없으면 생김새만 본다 — 덮어쓴 수집 파일의 12/07 로 옛 글을 막지 않는다
    code, out = _run(tmp_path, OLD, "post.html", AFTER)
    assert code == 0, out


def test_cli_date_flag_wins(tmp_path):
    code, out = _run(tmp_path, OLD, "post.html", BEFORE, "--date", AFTER)
    assert code == 1 and "「시장 판단 및 전략」 섹션이 없다" in out
    code, out = _run(tmp_path, NEW, "post.html", BEFORE, "--date", AFTER)
    assert code == 0, out
