"""Run economic-data collection from the calendar prepared before the session."""

import json
from pathlib import Path

from .macro_metrics import INDICATOR_RELEASE

# Additional raw series used by the macro lens that update with a named release.
LENS_RELEASES = {
    **dict.fromkeys(('PCEPILFE', 'IA001260M', 'PSAVERT', 'PCETRIM12M159SFRBDAL'), 'pce'),
    **dict.fromkeys(('CPIAUCSL', 'MEDCPIM158SFRBCLE'), 'cpi'),
    **dict.fromkeys(('UNRATE', 'UNRATEMDLR', 'U6RATE', 'LNS12300060', 'LNS11300060', 'UNEMPLOY',
                    'PAYEMS', 'USPBS', 'CES6562000001', 'USLAH', 'USCONS', 'USGOVT', 'MANEMP',
                    'CES0500000003'), 'employment'),
    **dict.fromkeys(('JTSJOL', 'JTSQUR', 'JTSHIR', 'JTSLDR'), 'jolts'),
    'PERMIT': 'housing-starts',
}


def _events(book):
    return (book.get('events') or []) + (book.get('collection_events') or [])


def _slug(event):
    key = event['key']
    date = event['date'].replace('-', '')
    if key.startswith('release-') and key.endswith('-' + date):
        return key[8:-9]
    return ''


def due(book, day):
    return {_slug(e) for e in _events(book)
            if e.get('kind') == 'release' and e.get('date') == day
            and (e.get('time_et') or '') <= '16:00'} - {''}


def retain(previous, future, day):
    # The public calendar starts tomorrow. Retain today's inputs for a forced retry.
    events = {e['key']: e for e in _events(previous) if e.get('kind') == 'release' and e.get('date') == day}
    events.update({e['key']: e for e in future if e.get('kind') == 'release'})
    return sorted(events.values(), key=lambda e: (e['date'], e['key']))


def read(path):
    try:
        book = json.loads(Path(path).read_text(encoding='utf-8'))
        return book if isinstance(book, dict) else {}
    except (OSError, ValueError):
        return {}


class SeriesCache:
    def __init__(self, datadir, day, releases, groups):
        self.path = Path(datadir) / 'history' / 'macro_series.json'
        self.day = day
        self.releases = releases
        self.groups = groups
        self.records = read(self.path)
        self.dirty = False

    def series(self, sid, fetch, diagnostics=None):
        if sid not in self.groups:
            return fetch(sid)
        old = self.records.get(sid) or {}
        checked = old.get('checked', '')
        if checked > self.day:
            # A historic run must neither read nor overwrite a later vintage.
            return None
        if old.get('rows') and (checked == self.day or self.groups[sid] not in self.releases):
            return [tuple(pair) for pair in old['rows']]
        rows = fetch(sid)
        if rows:
            normalized = [[str(date), float(value)] for date, value in rows]
            if old.get('rows') == normalized:
                # The release may be on the agency's site before FRED posts it.
                # Leave the cache open to a retry on this release day.
                return rows
            blank, unclear = diagnostics(sid) if diagnostics else (None, None)
            self.records[sid] = {'checked': self.day, 'rows': normalized,
                                 'blank': [str(d) for d in blank] if blank is not None else None,
                                 'unclear': [str(d) for d in unclear] if unclear is not None else None}
            self.dirty = True
        return rows

    def diagnostics(self, sid):
        item = self.records.get(sid) or {}
        if item.get('checked', '') <= self.day:
            return item.get('blank'), item.get('unclear')
        return None, None

    def save(self):
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.records, separators=(',', ':'), sort_keys=True) + '\n', encoding='utf-8')
        tmp.replace(self.path)
        self.dirty = False


def econ_groups(config):
    groups = dict(LENS_RELEASES)
    groups.update({row[2]: INDICATOR_RELEASE[row[1]] for row in config})
    return groups
