"""The W52 recovery must continue to match the originally published snapshots."""
from hashlib import sha256
import json
from pathlib import Path

from scripts.us import period

ROOT = Path(__file__).resolve().parents[3]
GROUPS = ('indices', 'sectors', 'fx', 'commodities', 'memory', 'ai_infra', 'mlcc')


def test_2026_week52_history_matches_original_daily_inputs():
    rows = [json.loads(line) for line in (ROOT / 'data/history/market.jsonl').read_text().splitlines()]
    by_day = {row['report_date']: row for row in rows}
    for day in ('2026-12-21', '2026-12-22'):
        proof = json.loads((ROOT / f'verification/us/{day}.json').read_text())
        [item] = [item for item in proof['inputs']['files'] if item['path'].endswith('/market_data.json')]
        raw = (ROOT / 'research/us/evidence' / item['sha256']).read_bytes()
        assert sha256(raw).hexdigest() == item['sha256']
        source, saved = json.loads(raw), by_day[day]
        assert source['report_date'] == day
        for group in GROUPS:
            for name, value in saved.get(group, {}).items():
                observed = source[group][name]
                assert value == observed['last'], (day, group, name)
                assert saved['dates'][group][name] == observed['date'], (day, group, name)
    closes, yields = period.series_from(rows, as_of='2026-12-24')
    aggregate = period.build('weekly', '2026-W52', closes, yields, [])
    saved = json.loads((ROOT / 'data/weekly/2026-W52.json').read_text())
    assert aggregate['series'] == saved['series']
    assert period.yields_basis(rows, '2026-12-24') == saved['yields_basis']
