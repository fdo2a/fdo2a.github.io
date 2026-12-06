import { WorkflowEntrypoint } from 'cloudflare:workers';
import { sendTrial, trial } from './dispatch.mjs';

export class JapanPrivateClock extends WorkflowEntrypoint {
  async run(event, step) {
    const plan = await step.do('Validate the private trial time', async () => {
      const checked = trial(event.payload);
      if (!this.env.REPORT_TRIAL_DISPATCH_TOKEN) {
        throw new Error('The private trial GitHub dispatch secret is missing');
      }
      if (checked.at <= Date.now()) {
        throw new Error('The private trial time has already passed');
      }
      return checked;
    });
    await step.sleepUntil('Wait for 18:20 Korea time', plan.at);
    return step.do('Dispatch one private trial', { retries: { limit: 0, delay: '1 second' } }, async () => {
      const sentAt = new Date().toISOString();
      const status = await sendTrial(plan, this.env.REPORT_TRIAL_DISPATCH_TOKEN);
      return { sentAt, status, session: plan.inputs.session };
    });
  }
}

export default {
  fetch() {
    return new Response(null, { status: 404 });
  },
};
