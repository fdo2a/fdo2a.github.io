import assert from 'node:assert/strict';
import { test } from 'node:test';
import { dispatchReplay, planReplay, scheduledLanes } from './clock.mjs';

test('US opens the same New York time across DST', () => {
  assert.deepEqual(scheduledLanes(Date.parse('2026-07-13T20:50:00Z')), ['us', 'us-news']);
  assert.deepEqual(scheduledLanes(Date.parse('2026-12-14T21:50:00Z')), ['us', 'us-news']);
  assert.deepEqual(scheduledLanes(Date.parse('2026-12-14T20:50:00Z')), []);
});

test('Seoul slots retain weekday and weekly boundaries', () => {
  assert.deepEqual(scheduledLanes(Date.parse('2026-12-14T09:00:00Z')), ['kr', 'kr-news']);
  assert.deepEqual(scheduledLanes(Date.parse('2026-12-14T04:00:00Z')), ['jp-weekly']);
  assert.deepEqual(scheduledLanes(Date.parse('2026-12-19T06:00:00Z')), ['us-weekly', 'kr-weekly']);
  assert.deepEqual(scheduledLanes(Date.parse('2026-12-19T09:00:00Z')), []);
});

test('the clock sends only configured frozen cases to the private workflow', async () => {
  const slot = '2026-12-14T09:00:00.000Z';
  const cases = { kr: { commit: 'a'.repeat(40), key: '2026-12-14', slot } };
  const [input, ...rest] = planReplay(Date.parse(slot), cases);
  assert.deepEqual(rest, []);
  assert.deepEqual(input, { kind: 'kr', ...cases.kr, slot });
  await dispatchReplay(input, 'fixture', async (url, request) => {
    assert.match(url, /repos\/fdo2a\/review-runner\/actions\/workflows\/codex-report-replay.yml\/dispatches$/);
    assert.equal(request.redirect, 'error');
    assert.deepEqual(JSON.parse(request.body), { ref: 'main', inputs: input });
    return new Response(null, { status: 204 });
  });
  await assert.rejects(dispatchReplay(input, 'fixture', async () => new Response(null, { status: 403 })), /403/);
  assert.deepEqual(planReplay(Date.parse(slot), {}), []);
  assert.deepEqual(planReplay(Date.parse('2026-12-15T09:00:00Z'), cases), []);
  assert.throws(() => planReplay(Date.parse(slot), { kr: { ...cases.kr, key: '2026-W50' } }),
                /Invalid frozen replay input/);
});
