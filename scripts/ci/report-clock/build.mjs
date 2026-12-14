import { copyFile, mkdir, writeFile } from 'node:fs/promises';

const output = new URL('./.cloudflare/output/v0/', import.meta.url);
const worker = new URL('workers/default/', output);
const bundle = new URL('bundle/', worker);
const files = ['index.mjs', 'clock.mjs'];
await mkdir(bundle, { recursive: true });
await Promise.all(files.map(file => copyFile(new URL(file, import.meta.url), new URL(file, bundle))));

await writeFile(new URL('config.json', output), JSON.stringify({
  buildContext: { isPreview: false },
}));
await writeFile(new URL('worker.config.json', worker), JSON.stringify({
  name: 'fdo2a-private-report-clock',
  compatibilityDate: '2026-12-01',
  workersDev: false,
  previewUrls: false,
  manifest: {
    type: 'complete',
    mainModule: 'index.mjs',
    modules: Object.fromEntries(files.map(file => [file, { type: 'esm' }])),
  },
}));
