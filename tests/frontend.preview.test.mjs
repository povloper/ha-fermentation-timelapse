import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Window} from 'happy-dom';
import {pathToFileURL} from 'node:url';
import path from 'node:path';

const browser = new Window({url: 'http://homeassistant.local/'});
for (const key of ['window', 'document', 'HTMLElement', 'Element', 'Node', 'Document', 'ShadowRoot', 'CSSStyleSheet', 'customElements', 'MutationObserver', 'CustomEvent', 'Event', 'navigator']) {
  Object.defineProperty(globalThis, key, {configurable: true, value: key === 'window' ? browser : browser[key]});
}
await import(`${pathToFileURL(path.resolve('custom_components/fermentation_timelapse/www/fermentation-timelapse.js')).href}?preview-test=1`);

test('active-session preview is available and calls generation with preview mode', async () => {
  const calls = [];
  const wsCalls = [];
  const session = {
    id: '0123456789abcdef0123456789abcdef',
    name: 'Active dough',
    status: 'running',
    frame_count: 2,
    started: '2026-11-25T08:00:00+00:00',
    preview_video: {status: 'generated', progress: 100, fps: 10},
  };
  const hass = {
    locale: {language: 'en'},
    callWS: async (message) => {
      wsCalls.push(message);
      if (message.type.endsWith('/list')) return {entries: [{id: 'entry-1', name: 'Dough', camera: 'camera.dough', session, interval: 300, fps: 10, latest_preview_capture:{id:'preview-id',time:'2026-11-25T08:02:00Z',freshness:'verified'}}]};
      if (message.type.endsWith('/sessions')) return {sessions: [session]};
      if (message.type.endsWith('/frames')) return {frames: [], offset: 0, total: 2};
      if (message.type.endsWith('/logs')) return {records: []};
      return {};
    },
    callService: async (...args) => calls.push(args),
  };
  const panel = document.createElement('fermentation-timelapse-panel');
  panel.hass = hass;
  document.body.append(panel);
  await new Promise((resolve) => setTimeout(resolve, 30));
  await panel.updateComplete;
  assert.ok([...panel.shadowRoot.querySelectorAll('video')].some((video) => video.getAttribute('src')?.endsWith('/preview.mp4')));
  const showLatest = [...panel.shadowRoot.querySelectorAll('button')].find((button) => button.textContent.includes('Show latest preview'));
  assert.ok(showLatest, 'latest still can be shown and closed');
  showLatest.click();
  await panel.updateComplete;
  assert.ok([...panel.shadowRoot.querySelectorAll('img')].some((image) => image.getAttribute('src')?.includes('/preview.jpg?v=preview-id')));
  const closePreview = [...panel.shadowRoot.querySelectorAll('button')].find((button) => button.textContent.includes('Close preview'));
  assert.ok(closePreview);
  closePreview.click();
  await panel.updateComplete;
  assert.ok(![...panel.shadowRoot.querySelectorAll('img')].some((image) => image.getAttribute('src')?.includes('/preview.jpg?v=preview-id')));
  assert.ok(panel.shadowRoot.querySelector('input[type="number"][max="359"]'), 'rotation control is rendered');
  const still = [...panel.shadowRoot.querySelectorAll('button')].find((button) => button.textContent.includes('Fes una captura') || button.textContent.includes('Take a preview still'));
  assert.ok(still, 'unsaved still preview button is rendered');
  still.click();
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.ok(wsCalls.some((call) => call.type === 'fermentation_timelapse/capture_preview'));
  const preview = [...panel.shadowRoot.querySelectorAll('button')].find((button) => button.textContent.includes('Generate preview'));
  assert.ok(preview, 'active session preview button is rendered');
  preview.click();
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.ok(wsCalls.some((call) => call.type === 'fermentation_timelapse/action' && call.action === 'generate_video' && call.data.preview === true));
  panel.remove();
  browser.happyDOM.abort();
});
