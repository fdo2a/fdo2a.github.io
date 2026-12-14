# Cloud report replay clock

This Worker dispatches the private GitHub replay workflow for cases explicitly configured in `REPORT_REPLAY_CASES`. A case contains a report kind, its published date or weekly key, a full commit hash for frozen evidence, and the exact one-time UTC slot in ISO 8601 form. Later ticks skip that case. The Worker has no public route. The private workflow has no publication permissions and stores reports only as temporary private artifacts.

The clock uses 16:50 in New York for US briefs and news, 18:00 Korea time for KR briefs and news, 13:00 Korea time for the Japan weekly trial, and Saturday 15:00 Korea time for US and KR weekly trials. These are trial triggers. Live session and holiday checks still belong to the report runner.

Run `npm test` and `npm run build` from this directory. Validate the bundle with `cf deploy --prebuilt --dry-run`. The production operator configures the separate Worker, supplies a token scoped to dispatch the private workflow, sets the cases, and adds the schedule `0,50 4,6,9,20,21 * * *` in UTC. Add cases only after the private runner and its separate replay credential are verified.

The clock currently supports only historical replays. Live publication, retry handoff, and automatic recovery are separate cutover steps.
