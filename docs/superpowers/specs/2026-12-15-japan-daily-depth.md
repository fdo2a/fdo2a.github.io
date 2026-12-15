# Japan daily market analysis

The Japanese original previously had a single paragraph each for strategy and the trading session, except for additional research hypotheses. The author and reviewer now receive the same evidence for the prior view, the market's response and conditions for changing the view. Separate keys let them check each paragraph and the Korean translation independently.

## Inputs and compatibility

The presence of `desk` in the pinned snapshot selects the expanded edition. Historical snapshots retain their original layout, source selection and prior-view digest. Keep the old reader when deploying the collector. To stop creating expanded editions, revert the collector change first and finish any outstanding pinned run with its matching code.

- `scripts/japan/desk.py` calculates breadth within the Nikkei 225 only. It requires complete, reconciled contribution data. The three largest contributors in the direction of the index move and the remaining constituents are measured in index points. Their sum may differ from the official change by rounding. When the prior session fell, recovery is the current gain divided by that decline. Values above 100% are meaningful. A stock needs a matching code and matching close at the join. The prior snapshot comes from the immediately preceding session, published first, then a complete candidate.
- The collector samples Tokyo five-minute closes ending at 09:05, 11:30, 12:35 and 15:05. A missing sample leaves no reference. Official daily closes and the FX observation are independent. The writer cannot use these samples as session highs, lows or auction prices.
- A primary economic or company article can coexist with a closing report. The worker verifies a unique frozen URL and the source article time from 15:30 through 16:30 Tokyo time. A missing supplement is logged. The primary source remains required. Only metadata crosses the private handoff. The source digest includes both texts. The strategy and next conditions come from the previous verified Japanese page or the pinned Korean fallback. The previous-view digest covers them. Formal research decisions use the ledger.
- Each prose key must be reviewed. Only designated keys may contain `OMIT` and the translation must match. The rendered page removes those paragraphs. Counts and recovery figures use the same bound references as market prices. Comparisons, causal claims and implications are assessed in the independent review.

## Regression checks

| Change | Downstream use | Acceptance |
|---|---|---|
| Collection, contribution, intraday sampling | Frozen candidate, native references and number checks | `python3 -m pytest scripts/japan/tests/test_collect_daily.py scripts/japan/tests/test_collect_contrib.py scripts/japan/tests/test_desk.py` |
| Native evidence and paragraph keys | Reviewer, translation, page rendering, scheduled handoff, historical recheck | `python3 -m pytest scripts/japan/tests scripts/ja/tests scripts/common/tests/test_agent_docs.py` |
| Cross-pipeline changes | All report checks | `python3 -m pytest scripts` |
