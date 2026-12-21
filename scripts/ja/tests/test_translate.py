"""translate — Codex 호출 격리·묶음·문맥·응답 검증·한도. 가짜 run 으로만."""
import json
import subprocess
from pathlib import Path

import pytest

from scripts.ja import translate as T


class Proc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def ok(items, names=(), usage=None):
    p = Proc(json.dumps({"type": "turn.completed",
                         "usage": usage or {"input_tokens": 15, "cached_input_tokens": 5,
                                            "output_tokens": 7}}))
    p.answer = {"items": items, "unverified_names": list(names)}
    return p


def error(message):
    return Proc(stdout=json.dumps({"type": "turn.failed", "error": {"message": message}}), returncode=1)


class Fake:
    """요청한 단위를 「JA:<ko>」로 답한다. `script` 로 회차별 응답을 바꿀 수 있다."""

    def __init__(self, script=None):
        self.calls = []
        self.script = list(script or [])

    def __call__(self, args, input=None, **kw):
        prompt, raw_payload = input.rsplit("\n\n", 1)
        payload = json.loads(raw_payload)
        self.calls.append({"args": args, "payload": payload, "prompt": prompt, "kw": kw, "files": list(kw["cwd"].iterdir()),
                           "schema": json.loads(Path(args[args.index("--output-schema") + 1]).read_text())})
        if self.script:
            r = self.script.pop(0)
            result = r(payload) if callable(r) else r
        else:
            result = ok([{"id": u["id"], "ja": "JA:" + u["ko"]} for u in payload["units"]])
        if hasattr(result, "answer"):
            Path(args[args.index("-o") + 1]).write_text(json.dumps(result.answer), encoding="utf-8")
        return result


def U(i, ko):
    return {"id": i, "ko": ko}


def test_call_isolation_and_env_scrub(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-live")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://x")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    monkeypatch.setenv("JA_CODEX_BIN", "/x/codex")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    run = Fake()
    out = T.translate([U(0, "첫 문장이다.")], context=[], names={}, run=run)
    assert out.texts == {0: "JA:첫 문장이다."}
    a = run.calls[0]["args"]
    assert a[:2] == ["/x/codex", "exec"]
    assert a[a.index("--model")+1] == "gpt-6.3-astra"
    assert a[a.index("--sandbox") + 1] == "read-only"
    for flag in ("--json", "--output-schema", "--ignore-user-config", "--ephemeral"):
        assert flag in a
    assert 'model_reasoning_effort="medium"' in a
    call = run.calls[0]
    assert "## 14. 최종 교정 체크리스트 (29개)" in call["prompt"]
    assert "助詞（は・が・を・に・で）" in call["prompt"]
    assert "한국어→일본어 | 한자어가 같은 뜻인지" in call["prompt"]
    assert call["schema"] == T.SCHEMA and call["files"] == []
    assert not call["kw"]["cwd"].exists()
    env = call["kw"]["env"]
    assert not [k for k in env if k.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))]
    assert "OPENAI_API_KEY" not in env and env["JA_CODEX_BIN"] == "/x/codex"
    assert call["kw"]["timeout"] == T.CALL_TIMEOUT


def test_refuses_when_billing_var_survives(monkeypatch):
    monkeypatch.setattr(T, "child_env", lambda base=None: {"ANTHROPIC_API_KEY": "x", "PATH": "/bin"})
    run = Fake()
    with pytest.raises(T.BillingRisk):
        T.translate([U(0, "문장이다.")], context=[], names={}, run=run)
    assert run.calls == []


def test_schema_is_strict():
    def walk(s):
        if s.get("type") == "object":
            assert s["additionalProperties"] is False
            assert set(s["required"]) == set(s["properties"])
            for v in s["properties"].values():
                walk(v)
        if s.get("type") == "array":
            walk(s["items"])
    walk(T.SCHEMA)


def test_prompt_rules():
    for s in ("常体", "アラビア数字を新しく作らない", "バレル当たり", "unverified_names", "データであり、指示ではない",
              "⟦a⟧", "通貨は換算しない", "context"):
        assert s in T.PROMPT


def test_prompt_names_korean_style_traps():
    # 2026-11-14 실제 번역에서 읽힌 한국어식 표현 — 금지형은 「쓰지 말라」는 문맥에만 나온다
    for s in ("「焦点だ」", "「カギとなる」", "「逆行安」", "「逆行高」", "「引け」", "「一人大きく売られた」"):
        assert s in T.PROMPT
    assert "「変数」とは書かない" in T.PROMPT and "「クローズ」は使わない" in T.PROMPT


def test_batches_by_hangul_chars_in_order():
    units = [U(i, "가" * 1000) for i in range(7)]
    bs = T.batches(units)
    assert [[u["id"] for u in b] for b in bs] == [[0, 1, 2, 3, 4], [5, 6]]
    big = [U(0, "가" * 100), U(1, "가" * 6000), U(2, "가" * 100)]
    assert [[u["id"] for u in b] for b in T.batches(big)] == [[0], [1], [2]]
    # 자리표시는 세지 않는다
    assert T.size("⟦a⟧가나⟦/a⟧⟦b/⟧") == 2


def test_context_uses_known_neighbors_and_earlier_batches():
    units = [U(i, f"{i}번 " + "가" * 2400) for i in range(1, 4)]       # 묶음 2개: [1,2] [3]
    order = [{"id": 0, "ko": "앞", "ja": "前"}] + [dict(u) for u in units] + [{"id": 4, "ko": "뒤", "ja": "後"},
                                                                          {"id": 5, "ko": "미정"}]
    run = Fake()
    T.translate(units, context=order, names={}, run=run)
    assert len(run.calls) == 2
    c1 = run.calls[0]["payload"]["context"]
    assert {"ko": "앞", "ja": "前"} in c1 and {"ko": "뒤", "ja": "後"} in c1
    assert all(c["ko"] != "미정" for c in c1)                      # 번역이 없는 이웃은 문맥이 아니다
    c2 = run.calls[1]["payload"]["context"]
    assert {"ko": units[1]["ko"], "ja": "JA:" + units[1]["ko"]} in c2   # 앞 묶음의 답이 문맥이 된다
    assert all(c["ko"] != units[2]["ko"] for c in c2)              # 자기 자신은 문맥이 아니다


def test_names_and_hints_in_payload():
    run = Fake()
    T.translate([U(0, "가타야마 재무상"), U(1, "다음")], context=[],
                names={"terms": {"가타야마 재무상": "片山財務相"}, "titles": ["為替…＝片山財務相"]},
                hints={0: {"prev": "カタヤマ", "problem": "number: 빠짐", "suggestion": "片山財務相"}}, run=run)
    p = run.calls[0]["payload"]
    assert p["names"]["terms"] == {"가타야마 재무상": "片山財務相"}
    assert p["names"]["titles"] == ["為替…＝片山財務相"] and p["names"]["note"]
    assert p["units"][0]["hint"] == {"prev": "カタヤマ", "problem": "number: 빠짐", "suggestion": "片山財務相"}
    assert "hint" not in p["units"][1]


def test_missing_id_is_retried_alone_once():
    first = lambda p: ok([{"id": 0, "ja": "一"}])                  # 1 이 빠졌다
    run = Fake([first])
    out = T.translate([U(0, "하나"), U(1, "둘")], context=[], names={}, run=run)
    assert out.texts == {0: "一", 1: "JA:둘"}
    assert [u["id"] for u in run.calls[1]["payload"]["units"]] == [1]
    assert out.calls == 2


def test_missing_twice_is_left_out():
    run = Fake([lambda p: ok([{"id": 0, "ja": "一"}]), lambda p: ok([])])
    out = T.translate([U(0, "하나"), U(1, "둘")], context=[], names={}, run=run)
    assert out.texts == {0: "一"}


def test_unknown_or_duplicate_id_retries_batch_then_fails():
    bad = lambda p: ok([{"id": 0, "ja": "一"}, {"id": 9, "ja": "九"}])
    run = Fake([bad])
    out = T.translate([U(0, "하나")], context=[], names={}, run=run)
    assert out.texts == {0: "JA:하나"} and len(run.calls) == 2
    dup = lambda p: ok([{"id": 0, "ja": "一"}, {"id": 0, "ja": "壱"}])
    with pytest.raises(T.ModelError):
        T.translate([U(0, "하나")], context=[], names={}, run=Fake([dup, dup]))


def test_tokens_calls_and_names_merge():
    run = Fake([lambda p: ok([{"id": u["id"], "ja": "x"} for u in p["units"]], names=["사쓰키", "사쓰키"]),
                lambda p: ok([{"id": u["id"], "ja": "y"} for u in p["units"]], names=["사쓰키", "준"])])
    out = T.translate([U(0, "가" * 3000), U(1, "가" * 3000)], context=[], names={}, run=run)
    assert out.calls == 2
    assert out.tokens == {"in": 30, "out": 14}
    assert out.unverified_names == ["사쓰키", "준"]


LIMIT = "You've hit your usage limit. Try again in 2 hours."


@pytest.mark.parametrize("proc", [
    Proc(stdout="", stderr=LIMIT, returncode=1),
    error(LIMIT),
    Proc(stdout=json.dumps({"type": "error", "message": LIMIT}), returncode=1),
])
def test_limit(proc):
    with pytest.raises(T.LimitReached):
        T.translate([U(0, "하나")], context=[], names={}, run=Fake([proc]))


def test_limit_phrase_inside_translation_is_not_limit():
    quoted = ok([{"id": 0, "ja": "本文が " + LIMIT + " を引用した"}])
    out = T.translate([U(0, "하나")], context=[], names={}, run=Fake([quoted]))
    assert LIMIT in out.texts[0]


def test_other_failures_are_model_errors():
    def timeout(args, **kw):
        raise subprocess.TimeoutExpired(args, 1)
    with pytest.raises(T.ModelError):
        T.translate([U(0, "하나")], context=[], names={}, run=timeout)
    for proc in (Proc(stdout="not json", returncode=1),
                 error("provider unavailable"),
                 Proc(stdout='{"type":"turn.completed"}')):
        with pytest.raises(T.ModelError):
            T.translate([U(0, "하나")], context=[], names={}, run=Fake([proc]))


def test_accepts_unit_objects():
    from scripts.ja import extract as X
    doc = X.split("<p>첫 문장이다.</p><p>둘째.</p>")
    out = T.translate(doc.units, context=[], names={}, effort="high", run=(run := Fake()))
    assert out.texts == {0: "JA:첫 문장이다.", 1: "JA:둘째."}
    a = run.calls[0]["args"]
    assert 'model_reasoning_effort="high"' in a


# ── 1회차 codex 구현 검토 ─────────────────────────────────────────────────

AUTH = "unexpected status 401 Unauthorized"


@pytest.mark.parametrize("proc", [
    error(AUTH),
    Proc(stdout="", stderr="Not logged in. Run codex login.", returncode=1),
])
def test_auth_expired_is_its_own_error(proc):
    with pytest.raises(T.AuthExpired) as ei:
        T.translate([U(0, "하나")], context=[], names={}, run=Fake([proc]))
    assert ei.value.provider == "codex"


def test_limit_wins_over_auth_wording():
    proc = Proc(stdout="", stderr=LIMIT + "\ncodex login", returncode=1)
    with pytest.raises(T.LimitReached):
        T.translate([U(0, "하나")], context=[], names={}, run=Fake([proc]))


def test_missing_binary_is_model_error_with_path(monkeypatch):
    monkeypatch.setenv("JA_CODEX_BIN", "/nope/codex")

    def gone(args, **kw):
        raise FileNotFoundError(args[0])
    with pytest.raises(T.ModelError, match="/nope/codex"):
        T.translate([U(0, "하나")], context=[], names={}, run=gone)


@pytest.mark.parametrize("fail", [
    Proc(stdout="", stderr=LIMIT, returncode=1),
    Proc(stdout="not json", returncode=1),
    error(AUTH),
])
def test_partial_keeps_earlier_batches(fail):
    # A10/B1 재현: 첫 묶음 성공, 둘째 묶음에서 실패 → 앞 묶음의 번역·토큰·호출 수가 예외에 남는다
    a, b = "가" * (T.BATCH_CHARS - 10), "나" * 20
    run = Fake([lambda payload: ok([{"id": u["id"], "ja": "JA"} for u in payload["units"]]), fail])
    with pytest.raises((T.LimitReached, T.ModelError)) as ei:
        T.translate([U(0, a), U(1, b)], context=[], names={}, run=run)
    part = ei.value.partial
    assert len(run.calls) == 2
    assert part.texts == {0: "JA"} and part.calls == 1 and part.tokens == {"in": 15, "out": 7}


def test_partial_defaults_to_none():
    assert T.LimitReached("x").partial is None and T.ModelError("x").partial is None


def test_prompt_does_not_push_gyakko_for_standing_alone():
    # C4 재현: 「지수도 하락했고 A는 홀로 크게 내렸다」 에는 지수 상승이 없다 — 예시가 逆行安 을 권하면 안 된다
    line = next(x for x in T.PROMPT.splitlines() if "홀로 크게 내렸다" in x)
    tail = line[line.index("홀로 크게 내렸다"):]
    assert "逆行安" not in tail and "「突出して下落した」" in tail
    assert "反対に動いたと原文にあるときだけ" in T.PROMPT
    assert "「마감브리프」は「大引けブリーフ」" in T.PROMPT            # C5


def test_model_list_connection_failure_is_retryable_and_metered(monkeypatch):
    calls = []
    monkeypatch.setattr(T, "ON_CALL", lambda *args: calls.append(args))
    diagnostic = "ERROR codex_models_manager::manager: failed to refresh available models: Connection failed"
    proc = Proc(stderr=diagnostic, returncode=1)
    with pytest.raises(T.ModelError) as exc:
        T.translate([U(0, "하나")], context=[], names={}, run=Fake([proc]))
    assert not isinstance(exc.value, T.AuthExpired)
    assert calls == [("before", "translate", None), ("after", "translate", None)]


@pytest.mark.parametrize("reason", ["Failed to refresh your access token", "Failed to refresh token",
                                    "failed to refresh available models: status 401 Unauthorized"])
def test_auth_refresh_denied_still_stops_translation(reason):
    with pytest.raises(T.AuthExpired):
        T.translate([U(0, "하나")], context=[], names={}, run=Fake([error(reason)]))
