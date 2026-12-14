import { dispatchReplay, planReplay } from './clock.mjs';

export default {
  async scheduled(event, env) {
    const cases = JSON.parse(env.REPORT_REPLAY_CASES || '{}');
    const plans = planReplay(event.scheduledTime, cases);
    await Promise.all(plans.map(plan => dispatchReplay(plan, env.REPORT_REPLAY_DISPATCH_TOKEN)));
  },
  fetch() {
    return new Response(null, { status: 404 });
  },
};
