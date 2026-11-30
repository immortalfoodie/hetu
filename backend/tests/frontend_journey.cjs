// Exercise real persistence/localization functions without a browser or network.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const { webcrypto } = require('node:crypto');
const root = path.resolve(__dirname, '../..');
const stored = new Map();
const context = {
  document: { getElementById: () => ({}) },
  crypto: webcrypto, TextEncoder, TextDecoder, btoa, atob,
  localStorage: { getItem: k => stored.get(k) || null, setItem: (k, v) => stored.set(k, v) },
  fetch: async () => ({ ok: true, json: async () => ({ consents: [] }) }),
  window: { confirm: () => false },
};
const source = fs.readFileSync(path.join(root, 'frontend/app.js'), 'utf8').replace(
  'boot().catch(function () { renderOffline(false); });',
  'globalThis.testApp = { S, deviceKeys, saveJourney, loadJourney, localizeDownload, exportWord, settle: () => saveQueue };');
vm.runInNewContext(source, context);
(async () => {
  const app = context.testApp;
  Object.assign(app.S, { ready: true, venture: 'dairy', lang: 'mr', answers: { capital: 'yes' }, qi: 2,
    tab: 'tips', assess: { stage: 2 }, savedTools: { plan: { input: { budget: 12500 }, output: { result: 'Saved plan' } } } });
  app.deviceKeys.journey = Promise.resolve(await webcrypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']));
  app.saveJourney();
  await app.settle();
  const encrypted = stored.get('hetu_journey_v1');
  assert(!encrypted.includes('Saved plan'));
  assert(!encrypted.includes('12500'));
  const restored = await app.loadJourney();
  assert.equal(restored.qi, 2);
  assert.equal(restored.tab, 'tips');
  assert.equal(restored.tools.plan.input.budget, 12500);
  assert.equal(restored.answers.capital, 'yes');
  app.S.offline = true;
  app.S.answers = {};
  app.saveJourney();
  await app.settle();
  assert.equal(stored.get('hetu_journey_v1'), encrypted, 'Offline display must preserve the full journey');
  app.deviceKeys.journey = Promise.resolve(await webcrypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']));
  await assert.rejects(() => app.loadJourney());
  app.S.exportLocales = JSON.parse(fs.readFileSync(path.join(root, 'frontend/i18n/downloads.json'), 'utf8'));
  for (const lang of ['hi', 'mr']) {
    app.S.lang = lang;
    const result = await app.localizeDownload('Business plan\nPrice\n12500\nhttps://example.org', 'text/plain');
    assert(!result.includes('Business plan'));
    assert(!result.includes('Price'));
    assert(result.includes('12500'));
    assert(result.includes('https://example.org'));
    await assert.rejects(() => app.localizeDownload('Unmapped English paragraph', 'text/plain'));
  }
  app.S.lang = 'mr';
  assert.equal(await app.localizeDownload('दाम', 'text/plain', 'hi'), 'किंमत');
  console.log('Passed: encrypted journey round trip, key isolation, offline preservation, Hindi/Marathi exports, consent refusal, cross-language re-download.');
})().catch(error => { console.error(error); process.exitCode = 1; });
