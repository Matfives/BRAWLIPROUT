const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('app/static/analytics.js', 'utf8');
function run(overrides = {}) {
  const calls = [];
  const scripts = [];
  const context = {
    URL,
    navigator: {language: 'fr-FR', ...overrides.navigator},
    screen: {width: 1280, height: 720},
    location: {hostname: overrides.hostname || 'example.org', href: 'https://example.org/joueurs/SECRET?q=password'},
    localStorage: {getItem: () => overrides.disabled || null},
    window: {umami: {track: payload => calls.push(payload)}},
    document: {
      referrer: 'https://search.example.org/search?q=PRIVATE',
      getElementById: () => ({dataset: {enabled: overrides.enabled ?? '1', brand: 'BSTracker', website: 'test-id', path: '/joueurs/detail', domains: 'example.org'}}),
      createElement: () => ({dataset: {}}),
      head: {appendChild: script => { scripts.push(script); script.onload(); }},
    },
  };
  if (overrides.blocked) context.window = {};
  vm.runInNewContext(source, context);
  return {calls, scripts};
}
test('one sanitized pageview, automatic tracking disabled', () => {
  const {calls, scripts} = run();
  assert.equal(scripts.length, 1);
  assert.equal(scripts[0].src, 'https://cloud.umami.is/script.js');
  assert.equal(scripts[0].dataset.autoTrack, 'false');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/joueurs/detail');
  assert.equal(calls[0].title, 'BSTracker');
  assert.equal(calls[0].referrer, 'https://search.example.org');
  assert.ok(!JSON.stringify(calls).includes('PRIVATE'));
  assert.ok(!JSON.stringify(calls).includes('SECRET'));
});
test('DNT, GPC, local opt-out, unknown host: no tracker loaded', () => {
  for (const options of [{enabled: '0'}, {enabled: ''}, {navigator: {doNotTrack: '1'}}, {navigator: {globalPrivacyControl: true}},
    {disabled: '1'}, {hostname: 'localhost'}]) {
    const result = run(options);
    assert.equal(result.scripts.length, 0);
    assert.equal(result.calls.length, 0);
  }
});
test('blocked tracker does not break the page', () => assert.equal(run({blocked: true}).calls.length, 0));
