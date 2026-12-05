"""「시장 판단 및 전략」 — the merged judgment section of the US·KR·Japan daily (2026-12-04).

The old 「전략 코멘트」 (top) and 「시장 판단과 복기」 (bottom) repeated the same hypotheses and test
conditions; one section now carries the day's narrative, topic blocks (observation → interpretation
→ reassessment of related past judgments → what to watch) and the strategic implication.
Detailed test conditions stay in the research ledger.

Which contract a post follows is decided by its own structure, not only by its date:
- a post whose judgment section is titled TITLE follows the new contract on any date
  (the routine that runs the morning this lands, or a late post, may already write it);
- from REQUIRED_FROM (trading date = the post's file-name date) the new contract is mandatory;
- older posts without TITLE keep the old two-section contract (archive re-render, review gate).

Design: ../plans/2026-12-04-일간-시장판단-전략-합치기.md (outside the repo).
"""
import re

TITLE = '시장 판단 및 전략'
OLD_TOP = '전략 코멘트'
OLD_REVIEW = '시장 판단과 복기'
REQUIRED_FROM = '2026-12-07'

_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
_INERT = re.compile(r'<!--.*?-->|<(script|style|template|textarea)\b[^>]*>.*?</\1\s*>', re.S | re.I)
_H2 = re.compile(r'<h2\b[^>]*>(.*?)</h2>', re.S | re.I)
_TAG = re.compile(r'<[^>]+>')


def _titles(html):
    text = _INERT.sub(' ', html or '')
    return [re.sub(r'\s+', ' ', _TAG.sub('', m.group(1))).strip() for m in _H2.finditer(text)]


def has_new(html):
    """True when the post carries the merged section (an <h2> whose text is exactly TITLE)."""
    return TITLE in _titles(html)


def required(date):
    """The new contract is mandatory for this trading date (YYYY-MM-DD)."""
    return bool(_DAY.fullmatch(date or '')) and date >= REQUIRED_FROM


def layout(html, date=None):
    """'new' | 'old' | 'missing' — 'missing' = the date requires the new section and it is absent."""
    if has_new(html):
        return 'new'
    return 'missing' if required(date) else 'old'


def missing_message(where=''):
    return (f'{where}「{TITLE}」 섹션이 없다 — {REQUIRED_FROM} 거래일부터 「{OLD_TOP}」·「{OLD_REVIEW}」 대신 '
            f'이 섹션 하나로 쓴다').lstrip()
