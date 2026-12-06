const WORKFLOW = 'https://api.github.com/repos/fdo2a/review-runner/actions/workflows/jp-daily-shadow.yml/dispatches';

export function trial({ session, source_commit }) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(session) || !/^[a-f0-9]{40}$/.test(source_commit)) {
    throw new Error('Invalid trial session or source commit');
  }
  const start = new Date(session + 'T18:20:00+09:00');
  if (Number.isNaN(start.getTime()) || start.toISOString().slice(0, 10) !== session
      || [0, 6].includes(start.getUTCDay())) {
    throw new Error('Invalid trial trading date');
  }
  return {
    at: start.getTime(),
    inputs: { session, source_commit, data_commit: 'current' },
  };
}

export async function sendTrial(plan, secret, http = fetch) {
  if (!secret) {
    throw new Error('The private trial GitHub dispatch secret is missing');
  }
  const response = await http(WORKFLOW, {
    method: 'POST',
    redirect: 'error',
    headers: {
      Accept: 'application/vnd.github+json',
      Authorization: 'Bearer ' + secret,
      'Content-Type': 'application/json',
      'User-Agent': 'fdo2a-japan-private-report-clock',
    },
    body: JSON.stringify({ ref: 'main', inputs: plan.inputs }),
  });
  if (!response.ok) {
    throw new Error('Private report workflow dispatch failed: HTTP ' + response.status);
  }
  return response.status;
}
