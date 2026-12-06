import { copyFile, mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const directory = new URL('./.cloudflare/output/v1/', import.meta.url);
const worker = new URL('workers/default/', directory);
const bundle = new URL('bundle/', worker);
await mkdir(bundle, { recursive: true });
await Promise.all(['index.mjs', 'dispatch.mjs'].map(file =>
  copyFile(new URL(file, import.meta.url), new URL(file, bundle))));

const output = { producer: { name: 'report-private-clock', version: '1' }, buildContext: { isPreview: false } };
const config = {
  name: 'fdo2a-private-report-clock',
  compatibilityDate: '2026-12-01',
  workersDev: false,
  previewUrls: false,
  exports: { JapanPrivateClock: { type: 'workflow', name: 'fdo2a-jp-private-clock' } },
  manifest: {
    type: 'complete',
    mainModule: 'index.mjs',
    modules: { 'index.mjs': { type: 'esm' }, 'dispatch.mjs': { type: 'esm' } },
  },
};
await Promise.all([
  writeFile(new URL('config.json', directory), JSON.stringify(output)),
  writeFile(new URL('worker.config.json', worker), JSON.stringify(config)),
]);
console.log('Cloudflare Worker build:', fileURLToPath(directory));
