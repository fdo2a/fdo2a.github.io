import pytest

from scripts.japan import native_daily as N


def test_translation_cannot_change_scale_sign_or_omit_a_paragraph():
    ja = {"lead": "上限は2兆2,000億円。", "strategy": "増加しない。"}
    N.check_translation(ja, {"lead": "상한은 2조2,000억 엔이다.", "strategy": "늘지 않는다."})
    for bad in (
        {"lead": "상한은 2조2,000만 엔이다.", "strategy": "늘지 않는다."},
        {"lead": "상한은 2조2,001억 엔이다.", "strategy": "늘지 않는다."},
        {"lead": "상한은 2조2,000억 엔이다."},
    ):
        with pytest.raises(N.Invalid):
            N.check_translation(ja, bad)
    with pytest.raises(N.Invalid):
        N.check_translation({"boj_quote": "0.05％から0.1％"}, {"boj_quote": "0.1%에서 0.05%"})


def test_review_must_bind_every_paragraph_before_it_can_approve():
    src = {"lead": "引けた。", "strategy": "見極める。"}
    with pytest.raises(N.Invalid):
        N.approve({"reviewed": ["lead"], "findings": []}, src, "ja-page", {"snapshot": "abc"})
    a = N.approve({"reviewed": list(src), "findings": []}, src, "ja-page", {"snapshot": "abc"})
    N.check_approval(a, src, "ja-page", {"snapshot": "abc"})
    with pytest.raises(N.Invalid):
        N.check_approval(a, src | {"strategy": "引き上げる。"}, "ja-page", {"snapshot": "abc"})


def test_decimal_exchange_rate_is_filled_from_data_for_each_edition():
    refs = {"usd": ("fx.usdjpy.value", "159.653", "円", "엔")}
    with pytest.raises(N.Invalid):
        N.check_prose({"yen": "ドル円は159円653銭だった。"}, {"yen"}, "ja", refs)
    doc = {"yen": "ドル円は{{usd}}だった。"}
    N.check_prose(doc, {"yen"}, "ja", refs)
    assert N.render_text(doc["yen"], "ja", refs) == '<span data-ref="fx.usdjpy.value">159.653</span>円だった。'.join(
        ("ドル円は", ""))
    assert N.render_text("금리는 {{rate}}다.", "ko", {"rate": ("jgb.10Y.value", "1.42", "%", "%")},
                         {"rate": "2026-12-03"}) == '금리는 <span data-ref="jgb.10Y.value">1.42</span>%（2026-12-03）다.'


def test_fixed_label_localization_preserves_digits_and_units():
    masked, restore = N.protect_label("12월 7일, 159.653엔과 0.4배")
    assert not any(c.isdigit() for c in masked)
    result = restore(masked.replace("과", "と"))
    assert result == "12月 7日, 159.653円と 0.4倍"
    with pytest.raises(N.Invalid):
        restore(masked.replace("JPFIG_A_END", ""))


def test_fixed_label_cannot_reverse_a_sign():
    masked, restore = N.protect_label("+1.2%から−0.4%")
    assert "+" not in masked and "−" not in masked
    assert restore(masked) == "+1.2%から−0.4%"


def test_boj_quotes_are_exact_unique_and_the_korean_page_retains_the_japanese():
    quote1 = "経済や物価の見通しが実現していけば金融緩和の度合いを調整していく。"
    quote2 = "企業の賃金設定行動や海外経済の動向について引き続き丁寧に確認する。"
    verdict = {"due": [{"key": "boj-presser-20261030", "kind": "boj_presser", "date": "2026-11-02",
                        "meeting_date": "2026-10-30",
                        "sources": [{"ok": True, "url": "https://www.boj.or.jp/a.pdf",
                                     "text": "（答）\n" + quote1 + quote2}]}]}
    event = N.Boj(verdict)
    ja = dict(zip(event.keys, ("概要", quote1, quote2, "戦略", "条件")))
    ko = dict(zip(event.keys, ("개요", "경제와 물가 전망이 실현되면 금융완화 정도를 조절한다.",
                               "기업 임금과 해외 경제 동향을 계속 면밀히 살핀다.", "전략", "조건")))
    page = event.render(ko, "ko", ja)
    assert f'<blockquote lang="ja">{quote1}</blockquote>' in page
    assert f'<blockquote lang="ja">{quote2}</blockquote>' in page
    assert '<p class="cb-trans">경제와 물가' in page
    assert 'cb-trans' not in event.render(ja, "ja", ja)
    with pytest.raises(N.Invalid):
        event.render(ja | {"boj_quote_0_b": quote1}, "ja", ja | {"boj_quote_0_b": quote1})
    with pytest.raises(N.Invalid):
        wrong = ja | {"boj_quote_0_b": "この発言は原文にはないが引用に見える程度の長さで書いている。"}
        event.render(wrong, "ja", wrong)


def test_boj_scheduled_without_an_original_has_no_quote_slots():
    event = N.Boj({"due": [{"key": "boj-statement-20261218", "kind": "boj_statement",
                           "date": "2026-12-18", "sources": []}]})
    assert event.keys == ("boj_intro_0",)
    assert "blockquote" not in event.render({"boj_intro_0": "報道では決定があった。"}, "ja", {})


def test_boj_presser_cannot_attribute_the_reporters_question_to_the_governor():
    question = "金融政策に関して今回の会議の議論をもう少しご説明ください。"
    answer = "金融政策の緩和度合いは経済や物価の動向に応じて調整する。"
    source = {"ok": True, "url": "https://www.boj.or.jp/a.pdf", "text": f"（問）\n{question}\n（答）\n{answer}"}
    assert N._quote_matches(answer, source, "boj_presser")
    assert not N._quote_matches(question, source, "boj_presser")


def test_paired_review_of_original_restarts_japanese_approval(monkeypatch, tmp_path):
    from scripts import jp_native_daily as workflow

    calls = []
    original = {"title": "日銀の政策運営を見極め"}
    findings = [{"field": "title", "edition": "ja", "problem": "当日の売買動機を裏付ける資料がない"}]

    def build_once(*args):
        prepared, feedback, prefix = args[-4:-1]
        calls.append((prepared, feedback, prefix))
        if len(calls) == 1:
            raise workflow.OriginalNeedsRevision(original, findings)

    monkeypatch.setattr(workflow, "build_once", build_once)
    workflow.build(None, tmp_path, None, "test-input", prepared=tmp_path)
    assert calls[0] == (tmp_path, None, "")
    assert calls[1] == (None, {"rejected_draft": original, "review_required_changes": findings}, "recheck-1-")


def test_repeated_unbound_figure_goes_back_to_the_author():
    from scripts import jp_native_daily as flow
    failure = "어느 원본에도 없는 수치가 본문에 있다: 8000 — 스냅샷 값만 쓴다"
    assert not flow.repeated_unbound([failure])
    assert flow.repeated_unbound([failure, failure.replace('8000', '15')]) == ["15", "8000"]
    assert not flow.repeated_unbound([failure, "번역 오류"])
    assert not flow.repeated_unbound(["번역 오류", "번역 오류"])
    assert flow.repeated_unbound([failure, "다른 문제\n" + failure]) == ["8000"]


@pytest.mark.parametrize("label", ["fixed-ja-1", "author-1", "author-2", "translate-1", "translate-2"])
def test_native_calls_pin_astra_high(tmp_path, monkeypatch, label):
    from scripts import jp_native_daily as flow
    from scripts.ja.tests.test_translate import Fake, ok

    run = Fake([ok({"title": "日本"})])
    call = flow.translate.call
    monkeypatch.setattr(flow.translate, "call", lambda *a, **kw: call(*a, **kw, run=run))
    flow.Models(tmp_path).codex(label, "title", {"title": "test"}, ["title"])
    args = run.calls[0]["args"]
    assert args.count("--model") == 1 and args[args.index("--model") + 1] == "gpt-6.3-astra"
    assert [a for a in args if a.startswith("model_reasoning_effort=")] == ['model_reasoning_effort="high"']


def test_numeric_mismatch_between_two_unbound_checks_still_returns_to_author():
    from scripts import jp_native_daily as flow
    failure = "어느 원본에도 없는 수치가 본문에 있다: 8000 — 스냅샷 값만 쓴다"
    mismatch = "equity: 数値・通貨・規模・符号が変わった (number)"
    assert flow.repeated_unbound([failure, mismatch, failure]) == ['8000']
    assert not flow.repeated_unbound([failure, mismatch, failure.replace('8000', '15')])
    assert not flow.repeated_unbound([failure, mismatch, mismatch])


def test_private_translation_feedback_does_not_include_unrelated_figures():
    from scripts import jp_native_daily as flow
    ja = {'equity': '上位3社と{{usd}}、1,250、3', 'other': '987'}
    ko = {'equity': '상위 세 회사와 {{usd}}, 1,250, 3', 'other': '987'}
    with pytest.raises(N.Invalid) as held:
        N.check_translation(ja, ko)
    details = flow.numeric_feedback(held.value, ja, ko)
    assert details == {'field': 'equity', 'ja': ['3', '1250', '3'], 'ko': ['1250', '3']}
    assert '1250' not in flow.translation_failure_type(held.value)
    assert flow.numeric_feedback(N.Invalid('조립 불가'), ja, ko) is None


def test_review_history_survives_assembly_failure_in_same_round(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from scripts import jp_native_daily as flow

    seen = []
    def author(label, prompt, payload, keys):
        seen.append(dict(payload))
        return {'lead': label}

    def render(draft, *args):
        if draft['lead'] == 'author-2':
            raise N.Invalid('bad assembly')
        return draft['lead']

    daily = SimpleNamespace(packet={}, keys=['lead'], expanded=False, central_bank=SimpleNamespace(events=[]),
                            render=render, chrome=lambda f: '', binding=lambda a: {})
    models = SimpleNamespace(codex=author, review=lambda *a: {'reviewed': ['lead'], 'findings': ['bad source']})
    monkeypatch.setattr(flow, 'review_evidence', lambda d: {})
    monkeypatch.setattr(flow.native_handoff, 'metadata', lambda packet: {})
    with pytest.raises(N.Invalid, match='日本語原稿'):
        flow.build_once(daily, tmp_path, models, 'test', None, None, None, None, None, None, '')
    assert len(seen) == 4
    assert seen[2]['rejected_draft']['lead'] == 'author-2'
    assert 'bad source' in str(seen[2]['prior_checks'])
    assert 'bad assembly' in seen[2]['review_required_changes']


def test_review_prompt_lists_exact_keys_and_keeps_missing_review_blocking(monkeypatch, tmp_path):
    from scripts import jp_native_daily as flow
    draft = {'headline': '引け', 'today_turn': 'OMIT'}
    def review(prompt, **kwargs):
        assert '["headline", "today_turn"]' in prompt
        return {'reviewed': ['headline'], 'findings': []}
    monkeypatch.setattr(flow.review, '_call', review)
    result = flow.Models(tmp_path).review('review-ja-1', {'ja': draft})
    with pytest.raises(N.Invalid):
        N.approve(result, draft, 'html', {})


@pytest.mark.parametrize('label', ['review-ja-1', 'review-ja-resumed', 'review-pair-1'])
def test_review_respects_rendered_times_and_citation_scope(monkeypatch, tmp_path, label):
    from scripts import jp_native_daily as flow
    def review(prompt, **kwargs):
        for rule in ('16:30 JST', 'comment、comment_*、today、today_*', 'bar_end'):
            assert rule in flow.AUTHOR and rule in prompt
        assert 'rendered_fx' in prompt
        assert flow.RESEARCH_SCOPE in flow.AUTHOR and flow.RESEARCH_SCOPE in prompt
        assert '一社' in flow.RESEARCH_SCOPE and '反証' in flow.RESEARCH_SCOPE
        assert '変更のない段落' in prompt and 'OMIT' in prompt
        return {'reviewed': ['yen'], 'findings': []}
    monkeypatch.setattr(flow.review, '_call', review)
    flow.Models(tmp_path).review(label, {'ja': {'yen': '円'}})


def test_fx_evidence_uses_the_page_not_the_prose():
    from scripts import jp_native_daily as flow
    d = dict(session='2026-12-21', prev_session='2026-12-18',
             fx={'usdjpy': dict(label='USD/JPY', value=154.55, chg_pct=0.2)})
    page = '<section data-section="yen"><p>誤記 14:15</p>' + N.R._t_fx(d) + '</section>'
    table = flow.rendered_fx(page)
    assert '14:15' not in table and table.count('16:30 JST') == 2
    assert '154.55' in table and '12월 18일' in table
    assert flow.rendered_fx(page.replace('yen', 'other')) == ''
    missing = page.replace(N.R._t_fx(d), N.R._t_fx({}))
    assert '환율을 확인하지 못했다' in flow.rendered_fx(missing)
    assert '14:15' not in flow.rendered_fx(missing)


@pytest.mark.parametrize('lang', ['ja', 'ko'])
def test_broker_comparison_cannot_move_to_macro_or_hypothesis(lang):
    for key in ('comment', 'comment_other', 'today', 'today_cross', 'macro', 'hypothesis_0', 'yen'):
        def check():
            N.check_prose({key: '{{broker_dir_0}}'}, [key], lang, {}, {'broker_dir_0': {}})
        if key in ('macro', 'hypothesis_0', 'yen'):
            with pytest.raises(N.Invalid, match='リサーチ'):
                check()
        else:
            check()


@pytest.mark.parametrize('phrase', ['TOPIX-17シリーズ', 'ＴＯＰＩＸ－１７', '東証33業種', '３３ 業種',
                                    'トピックス17シリーズ', 'TOPIX—17シリーズ', '東証の33種類の業種'])
def test_sector_count_feedback_before_translation(phrase):
    from scripts import jp_native_daily as flow
    from types import SimpleNamespace
    with pytest.raises(N.Invalid, match='comment_evidence'):
        flow.check_sector_counts(SimpleNamespace(replay=False), {'comment_evidence': phrase})
    flow.check_sector_counts(SimpleNamespace(replay=True), {'comment_evidence': phrase})
    flow.check_sector_counts(SimpleNamespace(replay=False), {
        'news_body': phrase, 'boj_quote_0': phrase, 'comment': '12月17日。30年債。上位3社と{{top_three}}。'})
    assert '業種数' in flow.REVIEW and '業種数' in flow.AUTHOR


@pytest.mark.parametrize('failure', ['', 'ja', 'ko', 'pair-ja', 'always'])
def test_editorial_pair_requires_both_fresh_reviews_and_falls_back(monkeypatch, tmp_path, failure):
    from types import SimpleNamespace
    from scripts import jp_native_daily as flow
    seed = {'ja': {'yen': '円'}, 'ko': {'yen': '엔'}}
    calls, checks = [], []
    def codex(label, prompt, payload, keys):
        calls.append(label)
        return {'yen': '円高' if 'author' in label else '엔화 강세'}
    def review(label, payload):
        calls.append(label)
        bad = (failure == 'ja' and label == 'review-ja-1' or
               failure in ('ko', 'pair-ja') and label == 'review-pair-1' or
               failure == 'always' and 'pair' in label)
        return {'reviewed': ['yen'], 'findings': [{'edition': 'ko' if failure in ('ko', 'always') else 'ja'}] if bad else []}
    def frame(fn):
        calls.append('chrome')
        return 'fixed'
    daily = SimpleNamespace(packet={}, keys=['yen'], expanded=False, central_bank=SimpleNamespace(events=[]),
                            render=lambda prose, *a, **kw: prose['yen'], chrome=frame, binding=lambda a: {},
                            session='2026-12-21', check_ko=lambda html, prose: checks.append(html))
    models = SimpleNamespace(codex=codex, review=review)
    monkeypatch.setattr(flow, 'review_evidence', lambda d: {})
    monkeypatch.setattr(flow.native_handoff, 'metadata', lambda packet: {})
    def run():
        flow.build(daily, tmp_path, models, 'test', paired_draft=seed)
    if failure == 'always':
        with pytest.raises(N.Invalid, match='韓国語訳'):
            run()
        assert len(checks) == 4 and not (tmp_path / 'pair.json').exists()
        return
    run()
    assert calls[:2] == ['chrome', 'review-ja-1']
    assert 'review-pair-1' in calls
    if not failure:
        assert calls == ['chrome', 'review-ja-1', 'review-pair-1']
    if failure == 'ja':
        assert 'author-2' in calls and checks == ['엔화 강세']
    if failure == 'ko':
        assert 'translate-2' in calls and checks == ['엔', '엔화 강세']
    if failure == 'pair-ja':
        assert 'recheck-1-author-1' in calls and 'recheck-1-translate-1' in calls
    pair = flow.json.loads((tmp_path / 'pair.json').read_bytes())
    for lang in ('ja', 'ko'):
        assert pair['approvals'][lang]['html_sha256'] == N.digest((tmp_path / f'{lang}.html').read_text())


def test_pair_review_retains_korean_finding_when_original_restarts(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from scripts import jp_native_daily as flow
    seed = {'ja': {'yen': '円', 'macro': '景気'}, 'ko': {'yen': '엔', 'macro': '경기'}}
    payloads, prompts, review_payloads = {}, {}, []
    def codex(label, prompt, payload, keys):
        payloads[label] = payload.copy()
        prompts[label] = prompt
        return {'yen': '円高', 'macro': '景気'} if 'author' in label else {'yen': '엔화 강세', 'macro': '경기'}
    def review(label, payload):
        review_payloads.append(payload.copy())
        if label == 'review-pair-1':
            return {'reviewed': ['yen', 'macro'], 'findings': [
                {'edition': 'ja', 'field': 'yen', 'problem': 'original issue'},
                {'edition': 'ko', 'field': 'yen', 'problem': 'stale after revision'},
                {'edition': 'ko', 'field': 'macro', 'problem': 'translation issue'},
                {'edition': 'ko', 'field': 'removed', 'problem': 'old field'},
            ]}
        return {'reviewed': ['yen', 'macro'], 'findings': []}
    daily = SimpleNamespace(packet={}, keys=['yen', 'macro'], expanded=False, central_bank=SimpleNamespace(events=[]),
                            render=lambda prose, *a, **kw: prose['yen'] + prose['macro'], chrome=lambda fn: 'fixed',
                            binding=lambda a: {}, session='2026-12-21', check_ko=lambda html, prose: None)
    monkeypatch.setattr(flow, 'review_evidence', lambda d: {})
    monkeypatch.setattr(flow.native_handoff, 'metadata', lambda packet: {})
    flow.build(daily, tmp_path, SimpleNamespace(codex=codex, review=review), 'test', paired_draft=seed)
    assert payloads['recheck-1-translate-1']['prior_korean_review'] == [
        {'edition': 'ko', 'field': 'macro', 'problem': 'translation issue'}]
    assert 'prior_korean_review' not in payloads['recheck-1-author-1']
    assert all('prior_korean_review' not in row for row in review_payloads)
    assert '新たに承認された日本語原稿と根拠' in prompts['recheck-1-translate-1']


def test_korean_findings_survive_multiple_original_restarts(monkeypatch, tmp_path):
    from scripts import jp_native_daily as flow
    seen = []
    def build_once(*args):
        feedback = args[-3]
        seen.append(feedback)
        if len(seen) == 1:
            raise flow.OriginalNeedsRevision({'yen': '円'}, [{'edition': 'ja'}], [{'edition': 'ko', 'field': 'yen', 'problem': 'first'}])
        if len(seen) == 2:
            raise flow.OriginalNeedsRevision({'yen': '円高'}, [{'edition': 'ja'}], [{'edition': 'ko', 'field': 'yen', 'problem': 'second'}])
    monkeypatch.setattr(flow, 'build_once', build_once)
    flow.build(None, tmp_path, None, 'test')
    assert seen[2]['prior_korean_review'] == [
        {'finding': {'edition': 'ko', 'field': 'yen', 'problem': 'first'}, 'source': '円'},
        {'finding': {'edition': 'ko', 'field': 'yen', 'problem': 'second'}, 'source': '円高'}]


def test_korean_index_groups_use_same_wording_rules_in_translation_and_review():
    from scripts import jp_native_daily as flow
    for prompt in (flow.TRANSLATE, flow.REVIEW):
        assert '「지수 기여」「기여도」を使わず' in prompt
        assert '銘柄群ごと' in prompt and '集計対象、符号、単位' in prompt
        assert '합계는 …였다' in prompt and '下落の動詞を重ねない' in prompt
        assert '自動生成の個別銘柄欄' in prompt


def test_index_unit_conflict_must_return_to_japanese_author():
    from scripts import jp_native_daily as flow
    for prompt in (flow.AUTHOR, flow.REVIEW):
        assert '日経平均の節目' in prompt and '韓国語版の終値' in prompt
        assert '証券会社の資料にしかない価格帯' in prompt
        assert '比較自体を別の根拠に基づく分析に差し替える' in prompt
    assert '通貨を訳文だけで変えず' in flow.REVIEW
    assert '表の比較対象' in flow.REVIEW
    N.check_translation({'comment_strategy': '6万の大台'}, {'comment_strategy': '6만 포인트 선'})
    with pytest.raises(N.Invalid, match='currency'):
        N.check_translation({'comment_strategy': '6万円の大台'}, {'comment_strategy': '6만 포인트 선'})


def test_yen_particle_preserves_unrelated_references():
    from scripts.jp_native_daily import korean_endings
    raw = {'yen': '{{usd}}로, {{usd}}로는 {{usd}}로 마감했다. {{usd}}으로, {{nikkei}}로.'}
    assert korean_endings(raw) == {'yen': '{{usd}}으로, {{usd}}으로는 {{usd}}으로 마감했다. {{usd}}으로, {{nikkei}}로.'}


def test_rebound_ratio_and_padded_share_count_are_consistent_across_languages():
    from scripts import jp_native_daily as flow
    assert '직전 거래일 낙폭의 …를 만회했다' not in flow.TRANSLATE
    for prompt in (flow.TRANSLATE, flow.REVIEW):
        assert '이날 상승 폭은 직전 거래일 낙폭의' in prompt
        assert "100%を超える場合" in prompt and "当日騰落率とは区別" in prompt
    for prompt in (flow.AUTHOR, flow.REVIEW):
        assert '億と万の間' in prompt
    N.check_translation({'news_body': '17億758万株'}, {'news_body': '17억 758만 주'})
    with pytest.raises(N.Invalid, match='number'):
        N.check_translation({'news_body': '17億0758万株'}, {'news_body': '17억 758만 주'})
