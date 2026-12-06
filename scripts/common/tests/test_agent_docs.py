"""지침 문서 구조 게이트 (2026-09-05).

「앞으로 새로운걸 추가하더라도 지금 설정한 형태로 되도록 해」(사용자 지시)를
프롬프트가 아니라 검사로 강제한다. 이 레포의 다른 규율과 같은 방식이다 —
「매일 돌되 보통은 아무것도 하지 마」도 프롬프트로는 안 지켜져서 게이트로 옮겼다.

지키려는 형태:

    report/CLAUDE.md            얇은 라우터 (레포 밖 — CI 에는 없다)
    site/AGENTS.md              공통 규칙의 자리. codex 가 어디서든 읽는 유일한 곳
    site/CLAUDE.md              → AGENTS.md 심볼릭 링크
    site/scripts/<p>/CLAUDE.md  파이프라인 잎사귀. 그 코드를 건드리면 자동 로드
    site/scripts/<p>/AGENTS.md  → CLAUDE.md 심볼릭 링크
    docs/superpowers/specs/     설계 근거·사고 이력

**크기는 재지 않는다 (2026-12-06 사용자 지시 「32 KB 한도를 두지마」).** codex 는
기본값으로 지침 체인이 32,768 B 를 넘으면 꼬리부터 표시 없이 자르지만, 이제
`project_doc_max_bytes = 1048576` 을 `~/.codex-pinned/bin/codex`(모든 CLI 실행)와
`~/.codex/config.toml`(데스크톱 앱 자동화)에 넣어 1 MiB 까지 읽는다(56 KB 지침을
끝까지 읽는 것을 `codex debug prompt-input` 으로 확인). **0 은 「무제한」이 아니라
지침 파일을 아예 끈다**(같은 날 실측) — 무제한으로 하려고 0 을 넣지 말 것.
예전 바이트 예산 검사와 그 근거는 git 이력(이 파일의 2026-12-06 이전 판)에 있다.
"""

import os
import re

import pytest

_HERE = os.path.abspath(__file__)  # site/scripts/common/tests/test_agent_docs.py
REPO = os.path.dirname(  # site/
    os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
)

LEAVES = ("us", "kr", "thesis", "japan", "fund", "ja", "verification")

# 「고칠 때 이 spec 을 읽어라」 — 한국어·영어 어느 쪽이든 **조건부 지시**여야 한다.
# 맨 포인터는 읽히지 않는다(AGENTS.md 「Adding something new」 1항).
CONDITIONAL_POINTERS = ("고칠 때", "When changing this")

# 폐기된 경로를 「쓰지 말 것」이라고 적는 정상적인 주의문까지 실재 검사에 걸리면
# 이력을 남길 수 없다. 취소선으로 감싼 것만 예외로 둔다 — 넓은 예외("역사"라고
# 적기만 하면 통과)는 활성 경로까지 빠져나가게 한다.
_STRUCK = re.compile(r"~~[^~]*~~")


def _read(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as fh:
        return fh.read()


# ── 참조 추출 (순수 함수 — 합성 입력으로 직접 시험한다) ──────────────────────

_SPEC_RE = re.compile(r"docs/superpowers/specs/([^\s`)\]]+\.md)")
# 백틱 안의 경로, 마크다운 링크, 명령 인자가 붙은 경로를 모두 잡는다.
# 예전 정규식은 백틱 안에 **경로만** 있을 때만 잡아서 `scripts/x.py --flag` 와
# `[제목](scripts/x.py)` 를 통째로 놓쳤다(2026-09-06 codex 검토).
_SCRIPT_RE = re.compile(r"(?<![\w./-])(scripts/[\w./-]*\.py)")


def spec_refs(text):
    """문서가 지목하는 spec 파일 경로들. 취소선 안은 폐기 이력으로 보고 뺀다."""
    live = _STRUCK.sub("", text)
    return sorted({"docs/superpowers/specs/" + m for m in _SPEC_RE.findall(live)})


def script_refs(text):
    """문서가 지목하는 스크립트 경로들. 취소선 안은 폐기 이력으로 보고 뺀다."""
    return sorted(set(_SCRIPT_RE.findall(_STRUCK.sub("", text))))


def _leaf(name):
    return os.path.join("scripts", name, "CLAUDE.md")


# ── 형태 ────────────────────────────────────────────────────────────────


def test_shared_doc_exists():
    """공통 규칙은 site/AGENTS.md 에 있다 — 레포 루트 위는 codex 가 안 읽는다."""
    assert os.path.isfile(os.path.join(REPO, "AGENTS.md"))


@pytest.mark.parametrize("name", LEAVES)
def test_leaf_doc_exists(name):
    assert os.path.isfile(os.path.join(REPO, _leaf(name)))


def test_site_claude_is_symlink_to_agents():
    """site/ 만 방향이 반대다 — codex 가 AGENTS.md 를 읽으므로 그쪽이 실체."""
    link = os.path.join(REPO, "CLAUDE.md")
    assert os.path.islink(link), "site/CLAUDE.md 는 심볼릭 링크여야 한다 (사본 금지)"
    assert os.readlink(link) == "AGENTS.md"


@pytest.mark.parametrize("name", LEAVES)
def test_leaf_agents_is_symlink_to_claude(name):
    """사본을 만들면 조용히 갈라진다 — 2026-09-05 감사에서 `sed s/claude/Codex/`
    사본이 존재하지 않는 경로 10곳을 가리키고 있었다."""
    link = os.path.join(REPO, "scripts", name, "AGENTS.md")
    assert os.path.islink(link), f"scripts/{name}/AGENTS.md 는 심볼릭 링크여야 한다"
    assert os.readlink(link) == "CLAUDE.md"


def test_every_instruction_doc_is_declared():
    """등록하지 않은 지침 파일은 검사에서 통째로 빠진다 — 새 파이프라인을 만들고
    LEAVES 에 안 넣으면 참조 검사를 아무도 안 한다. 중간 디렉터리에 지침을
    하나 놓는 것만으로도 체인이 조용히 길어진다."""
    found = set()
    for root, _dirs, files in os.walk(os.path.join(REPO, "scripts")):
        if "CLAUDE.md" in files or "AGENTS.md" in files:
            found.add(os.path.relpath(root, os.path.join(REPO, "scripts")))
    assert found == set(LEAVES), (
        f"지침 파일이 있는 디렉터리 {sorted(found)} 가 등록 목록 {sorted(LEAVES)} 와 "
        f"다르다. 새 파이프라인이면 LEAVES 에 넣고, 중간 디렉터리 지침이면 "
        f"체인이 길어지므로 없앨 것."
    )


# ── 참조 무결성 ──────────────────────────────────────────────────────────


def _docs():
    yield "AGENTS.md", _read("AGENTS.md")
    for name in LEAVES:
        yield _leaf(name), _read(_leaf(name))


def test_referenced_specs_exist():
    """「고칠 때 이 spec 을 읽어라」가 없는 파일을 가리키면 이력이 유실된 것이다."""
    missing = []
    for where, text in _docs():
        for path in spec_refs(text):
            if not os.path.isfile(os.path.join(REPO, path)):
                missing.append(f"{where} → {path}")
    assert not missing, "존재하지 않는 spec 을 가리킨다:\n  " + "\n  ".join(missing)


def test_referenced_scripts_exist():
    """지침이 가리키는 스크립트 경로가 실재하는지."""
    missing = []
    for where, text in _docs():
        for path in script_refs(text):
            if not os.path.isfile(os.path.join(REPO, path)):
                missing.append(f"{where} → {path}")
    assert not missing, "존재하지 않는 스크립트를 가리킨다:\n  " + "\n  ".join(missing)


@pytest.mark.parametrize("name", LEAVES)
def test_leaf_names_a_real_spec_file(name):
    """**디렉터리 이름만으로는 통과시키지 않는다.** 예전 검사는 본문에
    `docs/superpowers/specs/` 라는 문자열 하나만 있어도 통과했다 — 계약을 전부
    지우고 그 한 줄만 남겨도 세 검사가 다 녹색이었다(2026-09-06 codex 재현)."""
    refs = spec_refs(_read(_leaf(name)))
    assert refs, (
        f"scripts/{name}/CLAUDE.md 가 **실제 spec 파일**을 지목하지 않는다. "
        f"디렉터리 경로만 적는 것으로는 부족하다 — 파일명까지 적을 것."
    )


@pytest.mark.parametrize("name", LEAVES)
def test_leaf_pointer_is_a_conditional_instruction(name):
    """맨 포인터는 읽히지 않는다. 「X 를 건드리기 전에 이 spec 을 읽는다」처럼
    **조건이 붙은 지시**여야 실제로 읽는다(AGENTS.md 「Adding something new」 1항)."""
    text = _read(_leaf(name))
    assert any(k in text for k in CONDITIONAL_POINTERS), (
        f"scripts/{name}/CLAUDE.md 에 조건부 포인터가 없다 — "
        f"{' / '.join(CONDITIONAL_POINTERS)} 중 하나로 「언제 읽어야 하는지」를 적을 것."
    )


# ── 게이트 자신을 시험한다 (합성 입력) ────────────────────────────────────
#
# 「게이트가 읽는 문장 ≠ 지켜야 할 것」이 이 레포가 되풀이해 밟은 자리다.
# 검사가 무엇을 놓치는지는 실제 문서로는 드러나지 않으므로 직접 먹여 본다.

def test_the_spec_check_rejects_a_bare_directory_string():
    assert spec_refs("상세는 docs/superpowers/specs/ 를 볼 것") == []
    assert spec_refs("`docs/superpowers/specs/2026-08-24-thesis-watch-design.md`") == [
        "docs/superpowers/specs/2026-08-24-thesis-watch-design.md"]


def test_the_script_check_sees_commands_and_links_too():
    """백틱 안에 **경로만** 있을 때만 잡던 옛 정규식은 정상 표기 다수를 놓쳤다."""
    assert script_refs("`scripts/a.py --flag` 를 돌린다") == ["scripts/a.py"]
    assert script_refs("[제목](scripts/b.py) 참고") == ["scripts/b.py"]
    assert script_refs("`python3 scripts/c.py posts/x.html`") == ["scripts/c.py"]
    assert script_refs("로직 `scripts/us/d.py`.") == ["scripts/us/d.py"]


def test_deprecated_paths_are_excused_only_when_struck_through():
    """폐기 이력을 남길 수 있어야 하지만, 예외는 좁아야 한다 — 「역사」라고
    적기만 하면 통과하는 넓은 예외는 활성 경로까지 빠져나가게 한다."""
    assert script_refs("~~scripts/gone.py~~ 는 삭제됐다") == []
    assert script_refs("옛날 이야기지만 `scripts/gone.py` 는 삭제됐다") == ["scripts/gone.py"]
