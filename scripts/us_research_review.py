#!/usr/bin/env python3
"""Run a private US ledger audit and optional closing-price and event comparisons."""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sys

if __package__ in {None, ''}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.common import research_ledger
from scripts.fund import calendar
from scripts.us import research_review as review


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def factor_status(data, through):
    paths = [data / name for name in ('fund_factors.json', 'fund_factors_inputs.json')]
    result = {'stock_exposure': 'unavailable', 'firm_credit': 'not_supplied',
              'option_surface': 'not_supplied'}
    if not all(p.is_file() for p in paths):
        return dict(result, snapshot_status='absent')
    try:
        report, inputs = [json.loads(p.read_text()) for p in paths]
        end = date.fromisoformat(report['window']['end']).isoformat()
        input_end = date.fromisoformat(inputs['window']['end']).isoformat()
        if max(end, input_end) > through:
            return dict(result, snapshot_status='after_cutoff')
        same = (bool(report.get('inputs_sha256'))
                and report['inputs_sha256'] == inputs.get('sha256')
                and report['window'] == inputs['window'])
        result.update(model=report['model'], report_end=end, input_end=input_end,
                      snapshot_status='matched' if same else 'mismatch', same_snapshot=same)
    except (ValueError, KeyError, TypeError):
        return dict(result, snapshot_status='invalid')
    return result


def run(site, through, studies=None, reasons=None):
    data = site / 'data'
    ledger = site / 'research/us'
    files = {'ledger': ledger / 'ledger.jsonl', 'prices': data / 'history/market.jsonl',
             'sessions': data / 'market_holidays.json', 'cli': Path(__file__),
             'analysis': Path(review.__file__), 'validator': Path(research_ledger.__file__),
             'calendar': Path(calendar.__file__)}
    for name, path in [('studies', studies), ('reasons', reasons),
                       ('factors', data/'fund_factors.json'), ('inputs', data/'fund_factors_inputs.json')]:
        if path is not None and path.is_file():
            files[name] = path
    hashes = {name: digest(path) for name, path in files.items()}
    records = research_ledger.read_records(ledger)
    if not records or any(row['market'] != 'us' for row in records):
        raise ValueError('expected a populated US ledger')
    rows = {}
    for line in files['prices'].read_text().splitlines():
        row = json.loads(line)
        day = date.fromisoformat(row['report_date']).isoformat()
        if day in rows:
            raise ValueError(f'duplicate US session {day}')
        rows[day] = row
    dates = calendar.load(files['sessions'])
    through = date.fromisoformat(through).isoformat() if through else max(rows)
    if through not in rows or not calendar.us_sessions(through, through, dates):
        raise ValueError('expected a covered US trading day with a market snapshot')
    settings = json.loads(studies.read_text()) if studies else {}
    annotations = json.loads(reasons.read_text()) if reasons else {}
    audit = review.audit(records, through, annotations)
    comparisons = {}
    for key, case in settings.get('comparisons', {}).items():
        end = min(case['end'], through)
        if case['start'] >= case['end']:
            raise ValueError('invalid study interval')
        item = dict(case=case, state='waiting')
        if case['start'] < end:
            result = review.compare(rows, dates, dict(case, end=end))
            state = 'partial' if end < case['end'] else 'complete'
            if 'error' in result:
                state = 'missing'
            elif ('peer_error' in result or 'error' in result['history']
                  or any('error' in w or 'sensitivity_error' in w for w in result['windows'].values())):
                state = 'degraded'
            item.update(measured_through=end, result=result, state=state)
        comparisons[key] = item
    events = {k: review.event_changes(v, through) for k, v in settings.get('events', {}).items()}
    availability = factor_status(data, through)
    if any(hashes[name] != digest(path) for name, path in files.items()):
        raise ValueError('inputs changed during review')
    return dict(through=through, sha256=hashes, audit=audit, comparisons=comparisons,
                events=events, availability=availability,
                scope='Private retrospective diagnostics by US session, never an official verdict. '
                      'Fixed equal weights. Close levels may be unadjusted for corporate actions. '
                      'Undated vintage rows are exploratory only. Sector ETFs may include the target. '
                      'No event quotes supplied means no event estimate.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, default=Path('.'))
    parser.add_argument('--through', help='US session date, defaults to last market snapshot')
    parser.add_argument('--studies', type=Path, help='private comparison/event specifications')
    parser.add_argument('--reasons', type=Path, help='manual notes keyed by closed review ID')
    result = run(**vars(parser.parse_args()))
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
