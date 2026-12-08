import json
from pathlib import Path
import subprocess

import pytest

from scripts.japan import native_daily as N
from scripts.japan import native_release as R

DATE = "2026-12-07"


def git(root, *cmd):
    return subprocess.check_output(["git", "-C", str(root), *cmd], text=True).strip()


def stage(tmp_path, ja="原本", ko="번역", prior=None):
    out = tmp_path / f"run-{len(list(tmp_path.glob('run-*')))}"
    out.mkdir()
    pair = {"session": DATE, "ja": {"title": ja, "summary": ja}, "ko": {"title": ko, "summary": ko}}
    repo = tmp_path / "repo"
    snapshot = {"session": DATE, "complete": True}
    context = {"session": DATE, "input_commit": git(repo, "rev-parse", "HEAD"), "corrects": prior,
               "snapshot_sha256": N.digest(snapshot), "research_sha256": N.digest([]),
               "prior_approvals_sha256": N.digest(R.owner(repo, prior, DATE)["approvals"]) if prior and prior != "wrong" else None}
    records = {}
    for lang in ("ja", "ko"):
        prose = pair[lang]
        page = N.finalize_page(f'<html lang="{lang}"><head><title>{prose["title"]}</title></head><body></body></html>')
        (out / f"{lang}.html").write_text(page, encoding="utf-8")
        if lang == "ko":
            context = context | {"original_approval_sha256": N.digest(records["ja"])}
        records[lang] = N.approve({"reviewed": list(prose), "findings": []}, prose, page, context)
    pair["approvals"] = records
    pair["corrects"] = prior
    (out / "pair.json").write_text(json.dumps(pair), encoding="utf-8")
    return out


@pytest.fixture
def repo(tmp_path):
    p = tmp_path / "repo"
    p.mkdir()
    git(p, "init", "-q")
    git(p, "config", "user.name", "Test")
    git(p, "config", "user.email", "test@example.test")
    (p / "unrelated.txt").write_text("기존 파일", encoding="utf-8")
    out = p / "japan/data/daily"
    out.mkdir(parents=True)
    (out / f"{DATE}.json").write_text(json.dumps({"session": DATE, "complete": True}))
    git(p, "add", "unrelated.txt", "japan")
    git(p, "commit", "-qm", "Base")
    return p


def test_preview_commits_both_languages_and_a_linked_correction(repo, tmp_path):
    first = R.advance(repo, stage(tmp_path))
    assert "<title>번역</title>" in git(repo, "show", first + f":japan/daily/{DATE}.html")
    assert "<title>原本</title>" in git(repo, "show", first + f":ja/japan/daily/{DATE}.html")
    corrected = R.advance(repo, stage(tmp_path, "訂正版", "정정 번역", prior=first), expected=first)
    assert git(repo, "rev-parse", corrected + "^") == first
    assert json.loads(git(repo, "show", corrected + ":japan/daily.json"))[0]["title"] == "정정 번역"
    assert json.loads(git(repo, "show", corrected + ":ja/japan/daily.json"))[0]["title"] == "訂正版"
    assert git(repo, "show", corrected + ":unrelated.txt") == "기존 파일"
    assert git(repo, "status", "--porcelain") == ""
    assert not (repo / "japan/daily" / f"{DATE}.html").exists()


def test_stale_or_independently_edited_translation_holds_both_versions(repo, tmp_path):
    h = R.advance(repo, stage(tmp_path))
    with pytest.raises(N.Invalid):
        R.advance(repo, stage(tmp_path, "改稿", "고침", prior="wrong"), expected=h)
    bad = stage(tmp_path, "改稿", "고침", prior=h)
    (bad / "ko.html").write_text("검토하지 않은판", encoding="utf-8")
    with pytest.raises(N.Invalid):
        R.advance(repo, bad, expected=h)
    assert git(repo, "rev-parse", R.PREVIEW_REF) == h


def test_legacy_runner_and_list_preserve_native_owner(repo, tmp_path):
    from scripts.ja import lists, runner

    tip = R.advance(repo, stage(tmp_path))
    git(repo, "checkout", "--detach", tip)
    assert R.html_path(DATE, "ko") not in runner.scope_tree(repo)
    assert json.loads(lists.build(repo)["ja/japan/daily.json"])[0]["title"] == "原本"
    (repo / R.owner_path(DATE)).write_text("{}", encoding="utf-8")
    assert R.html_path(DATE, "ko") not in runner.scope_tree(repo)
    assert json.loads(lists.build(repo)["ja/japan/daily.json"])[0]["title"] == "原本"


def test_perturbed_parent_cannot_reuse_a_review(repo, tmp_path):
    first = R.advance(repo, stage(tmp_path))
    checked = stage(tmp_path, "訂正", "정정", prior=first)
    p = checked / "pair.json"
    data = json.loads(p.read_text())
    data["approvals"]["ja"]["corrects"] = "a different parent"
    data["approvals"]["ko"]["corrects"] = "a different parent"
    data["approvals"]["ko"]["original_approval_sha256"] = N.digest(data["approvals"]["ja"])
    p.write_text(json.dumps(data))
    with pytest.raises(N.Invalid):
        R.advance(repo, checked, expected=first)
    assert R.preview_tip(repo) == first


def test_new_japanese_approval_rejects_old_matching_korean_text(repo, tmp_path):
    out = stage(tmp_path)
    first = R.advance(repo, out)
    next_out = stage(tmp_path, "校正後の原本", "번역", prior=first)
    p = next_out / "pair.json"
    before = json.loads((out / "pair.json").read_text())
    changed = json.loads(p.read_text())
    assert before["ko"] == changed["ko"]
    changed["approvals"]["ko"] = before["approvals"]["ko"]
    p.write_text(json.dumps(changed))
    with pytest.raises(N.Invalid):
        R.advance(repo, next_out, expected=first)
    assert R.preview_tip(repo) == first


def test_snapshot_recollected_after_review_blocks_preview(repo, tmp_path):
    out = stage(tmp_path)
    (repo / "japan/data/daily" / f"{DATE}.json").write_text(
        json.dumps({"session": DATE, "complete": True, "updated": True}))
    git(repo, "commit", "-qam", "Replace frozen inputs")
    with pytest.raises(N.Invalid, match="市場データが承認後に変わった"):
        R.advance(repo, out)
    assert R.preview_tip(repo) is None


def test_preview_requires_explicit_replacement_of_existing_japanese_edition(repo, tmp_path):
    path = repo / R.html_path(DATE, "ja")
    path.parent.mkdir(parents=True)
    old = "<html lang='ja'>旧版</html>"
    path.write_text(old, encoding="utf-8")
    git(repo, "add", "ja")
    git(repo, "commit", "-qm", "Existing Japanese edition")
    out = stage(tmp_path)
    with pytest.raises(N.Invalid):
        R.advance(repo, out)
    assert R.preview_tip(repo) is None
