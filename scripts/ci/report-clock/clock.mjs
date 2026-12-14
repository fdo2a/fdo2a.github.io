const seoul = new Intl.DateTimeFormat('en-US', {
  timeZone: 'Asia/Seoul', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const newYork = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
const workflow = 'https://api.github.com/repos/fdo2a/review-runner/actions/workflows/codex-report-replay.yml/dispatches';

export function scheduledLanes(timestamp) {
  const local = formatter => Object.fromEntries(
    formatter.formatToParts(timestamp).map(({ type, value }) => [type, value]),
  );
  const ny = local(newYork);
  const kr = local(seoul);
  const krTime = kr.hour + ':' + kr.minute;
  const due = [];
  if (weekdays.includes(ny.weekday) && ny.hour + ':' + ny.minute === '16:50') {
    due.push('us', 'us-news');
  }
  if (weekdays.includes(kr.weekday) && krTime === '18:00') due.push('kr', 'kr-news');
  if (weekdays.includes(kr.weekday) && krTime === '13:00') due.push('jp-weekly');
  if (kr.weekday === 'Sat' && krTime === '15:00') due.push('us-weekly', 'kr-weekly');
  return due;
}

function validKey(kind, key) {
  if (typeof key !== 'string' || key.startsWith('0000')) return false;
  if (!kind.endsWith('-weekly')) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(key)) return false;
    const day = new Date(key + 'T00:00:00Z');
    return Number.isFinite(day.getTime()) && day.toISOString().slice(0, 10) === key;
  }
  if (!/^\d{4}-W\d{2}$/.test(key)) return false;
  const week = Number(key.slice(-2));
  if (week !== 53) return week >= 1 && week <= 52;
  // An ISO week belongs to the calendar year of its Thursday.
  const year = key.slice(0, 4);
  return new Date(year + '-01-01T00:00:00Z').getUTCDay() === 4
    || new Date(year + '-12-31T00:00:00Z').getUTCDay() === 4;
}

export function planReplay(timestamp, cases) {
  const slot = new Date(timestamp).toISOString();
  const plans = [];
  for (const kind of scheduledLanes(timestamp)) {
    const configured = cases[kind];
    if (!configured || configured.slot !== slot) continue;
    const { key, commit } = configured;
    if (typeof commit !== 'string' || !/^[0-9a-f]{40}$/.test(commit)
        || !validKey(kind, key)) {
      throw new Error('Invalid frozen replay input');
    }
    plans.push({ kind, key, commit, slot });
  }
  return plans;
}

export async function dispatchReplay(input, secret, http = fetch) {
  if (!secret) throw new Error('The private replay dispatch secret is missing');
  const response = await http(workflow, {
    method: 'POST',
    redirect: 'error',
    headers: {
      Accept: 'application/vnd.github+json',
      Authorization: 'Bearer ' + secret,
      'Content-Type': 'application/json',
      'User-Agent': 'fdo2a-report-clock',
    },
    body: JSON.stringify({ ref: 'main', inputs: input }),
  });
  if (!response.ok) throw new Error('Report replay dispatch failed: HTTP ' + response.status);
}
