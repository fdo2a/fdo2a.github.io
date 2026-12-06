import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { sendTrial, trial } from './dispatch.mjs';

const source = 'a'.repeat(40);

test('uses the existing 18:20 Korea start time for the Tokyo trading date', () => {
  const plan = trial({ session: '2026-12-07', source_commit: source });
  assert.equal(new Date(plan.at).toISOString(), '2026-12-07T09:20:00.000Z');
  assert.deepEqual(plan.inputs, {
    session: '2026-12-07', source_commit: source, data_commit: 'current',
  });
});

test('rejects invalid dates, weekends, and mutable branch names', () => {
  for (const input of [
    { session: '2026-12-06', source_commit: source },
    { session: '2026-02-31', source_commit: source },
    { session: '2026-12-07', source_commit: 'main' },
  ]) {
    assert.throws(() => trial(input), /trial/);
  }
});

test('only the private trial is dispatched', async () => {
  const plan = trial({ session: '2026-12-07', source_commit: source });
  const http = async (url, init) => {
    assert.equal(url, 'https://api.github.com/repos/fdo2a/review-runner/actions/workflows/jp-daily-shadow.yml/dispatches');
    assert.equal(init.headers.Authorization, 'Bearer fake-secret');
    assert.deepEqual(JSON.parse(init.body), { ref: 'main', inputs: plan.inputs });
    return new Response(null, { status: 204 });
  };
  assert.equal(await sendTrial(plan, 'fake-secret', http), 204);
  await assert.rejects(sendTrial(plan, '', http), /secret/);
});
