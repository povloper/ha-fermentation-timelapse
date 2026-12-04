import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Window} from 'happy-dom';
import {pathToFileURL} from 'node:url';
import path from 'node:path';

const browser = new Window({url: 'http://homeassistant.local/'});
browser.prompt = () => '';
browser.confirm = () => true;
for (const key of ['window', 'document', 'HTMLElement', 'Element', 'Node', 'Document', 'ShadowRoot', 'CSSStyleSheet', 'customElements', 'MutationObserver', 'CustomEvent', 'Event', 'navigator']) {
  Object.defineProperty(globalThis, key, {configurable: true, value: key === 'window' ? browser : browser[key]});
}
await import(`${pathToFileURL(path.resolve('custom_components/fermentation_timelapse/www/fermentation-timelapse.js')).href}?browser-test=1`);

test('panel renders authenticated data and runs session controls in a browser DOM', async () => {
  const calls = [];
  const hass = {
    locale: {language: 'en'},
    callWS: async (message) => {
      calls.push(message);
      if (message.type.endsWith('/list')) return {entries: [{id: 'entry-1', name: 'Dough', camera: 'camera.dough', active: false, log_level: 'INFO'}]};
      if (message.type.endsWith('/sessions')) return {sessions: [{id: '0123456789abcdef0123456789abcdef', name: 'Test batch', status: 'finished', frame_count: 0, started: '2026-11-25T08:00:00+00:00'}]};
      if (message.type.endsWith('/frames')) return {frames: [], offset: 0, total: 0};
      if (message.type.endsWith('/logs')) return {records: []};
      return {};
    },
    callService: async (...args) => calls.push(args),
  };
  const panel = document.createElement('fermentation-timelapse-panel');
  panel.hass = hass;
  document.body.append(panel);
  await new Promise((resolve) => setTimeout(resolve, 20));
  await panel.updateComplete;
  assert.match(panel.shadowRoot.textContent, /Dough/);
  assert.match(panel.shadowRoot.textContent, /Test batch/);
  const start = [...panel.shadowRoot.querySelectorAll('button')].find((button) => button.textContent.trim() === 'Start');
  assert.ok(start, 'start control is rendered');
  start.click();
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.ok(calls.some((call) => !Array.isArray(call) && call.type.endsWith('/action') && call.action === 'start'));
  assert.ok(calls.some((call) => !Array.isArray(call) && call.type.endsWith('/sessions')));
  panel.remove();
});

test('panel hides live view for Blink official and shows it only when stream is supported', async () => {
  let liveSupported = false;
  const hass = {
    locale: {language: 'en'},
    callWS: async (message) => {
      if (message.type.endsWith('/list')) return {entries: [{id: 'blink-entry', name: 'Outdoor 4', camera: 'camera.outdoor_4', active: false, live_supported: liveSupported, log_level: 'INFO'}]};
      if (message.type.endsWith('/sessions')) return {sessions: []};
      if (message.type.endsWith('/frames')) return {frames: [], offset: 0, total: 0};
      if (message.type.endsWith('/logs')) return {records: []};
      return {};
    },
    callService: async () => {},
  };
  const panel = document.createElement('fermentation-timelapse-panel');
  panel.hass = hass;
  document.body.append(panel);
  await new Promise((resolve) => setTimeout(resolve, 20));
  await panel.updateComplete;
  assert.doesNotMatch(panel.shadowRoot.textContent, /Live video/);
  liveSupported = true;
  await panel.load();
  await panel.updateComplete;
  assert.match(panel.shadowRoot.textContent, /Live video/);
  panel.remove();
});

test('panel opens the latest saved frame and follows new captures', async () => {
  const sessionId = '0123456789abcdef0123456789abcdef';
  const frames = [
    {id: 1, file: '000001_20261125_080000.jpg', time: '2026-11-25T08:00:00+00:00', elapsed_seconds: 0, sensors: {temperature: {value: '25.5555', unit: '°C'}}},
    {id: 2, file: '000002_20261125_080500.jpg', time: '2026-11-25T08:05:00+00:00', elapsed_seconds: 300, sensors: {temperature: {value: '24.4999', unit: '°C'}}},
  ];
  const hass = {
    locale: {language: 'en'},
    callWS: async (message) => {
      if (message.type.endsWith('/list')) return {entries: [{id: 'entry-active', name: 'Active Dough', camera: 'camera.active', active: true, log_level: 'INFO', interval: 300, fps: 10, session: {id: sessionId, status: 'running', frame_count: 2, started: '2026-11-25T08:00:00+00:00', next_capture_at: '2026-11-25T08:10:00+00:00', last_frame: frames[1]}}]};
      if (message.type.endsWith('/sessions')) return {sessions: [{id: sessionId, name: 'Active Dough', status: 'running', frame_count: frames.length, started: '2026-11-25T08:00:00+00:00', last_frame: frames.at(-1)}]};
      if (message.type.endsWith('/frames')) return {frames, offset: message.page * 100, total: frames.length};
      if (message.type.endsWith('/timeline')) return {points: frames.map((frame, index) => ({index, time: frame.time, sensors: frame.sensors}))};
      if (message.type.endsWith('/logs')) return {records: []};
      return {};
    },
    callService: async () => {},
  };
  const panel = document.createElement('fermentation-timelapse-panel');
  panel.hass = hass;
  document.body.append(panel);
  await new Promise((resolve) => setTimeout(resolve, 20));
  await panel.updateComplete;
  const images = [...panel.shadowRoot.querySelectorAll('img')].map((image) => image.getAttribute('src'));
  assert.ok(images.some((source) => source?.includes(frames[1].file)), 'latest capture is visible on open');
  assert.match(panel.shadowRoot.textContent, /Temperature: 24\.5 °C/);
  assert.doesNotMatch(panel.shadowRoot.textContent, /24\.4999/);
  const slider = panel.shadowRoot.querySelector('input[type="range"]');
  slider.value = '0';
  slider.dispatchEvent(new browser.Event('input', {bubbles: true}));
  await panel.updateComplete;
  const selectedImage = panel.shadowRoot.querySelector('.frame-image img');
  assert.ok(selectedImage?.getAttribute('src')?.includes(frames[0].file), 'slider replaces the displayed image');
  assert.ok(panel.shadowRoot.textContent.includes('0:00'), 'capture countdown is rendered');
  panel.remove();
  browser.happyDOM.abort();
});

test('panel renders a chart for an arbitrary configured sensor', async () => {
  const sessionId = '0123456789abcdef0123456789abcdef';
  const points = [
    {index: 0, time: '2026-11-25T08:00:00+00:00', sensors: {'sensor.proofing_pressure': {value: '100.1'}}},
    {index: 1, time: '2026-11-25T08:05:00+00:00', sensors: {'sensor.proofing_pressure': {value: '101.3'}}},
  ];
  const hass = {
    locale: {language: 'en'},
    callWS: async (message) => {
      if (message.type.endsWith('/list')) return {entries: [{id: 'entry-extra-sensor', name: 'Dough', camera: 'camera.dough', active: false, log_level: 'INFO'}]};
      if (message.type.endsWith('/sessions')) return {sessions: [{id: sessionId, name: 'Dough', status: 'finished', frame_count: 2, started: points[0].time}]};
      if (message.type.endsWith('/frames')) return {frames: points.map((point, index) => ({id: index + 1, file: `${String(index + 1).padStart(6, '0')}_20261125_080000.jpg`, time: point.time, sensors: point.sensors})), offset: 0, total: 2};
      if (message.type.endsWith('/timeline')) return {points};
      if (message.type.endsWith('/logs')) return {records: []};
      return {};
    },
    callService: async () => {},
  };
  const panel = document.createElement('fermentation-timelapse-panel');
  panel.hass = hass;
  document.body.append(panel);
  await new Promise((resolve) => setTimeout(resolve, 20));
  await panel.updateComplete;
  assert.match(panel.shadowRoot.textContent, /sensor\.proofing_pressure/);
  assert.ok(panel.shadowRoot.querySelector('svg polyline'), 'custom sensor chart is rendered');
  panel.remove();
});

test('growth chart renders visible HTML points and lines for reliable measurements', async () => {
  const sessionId = '0123456789abcdef0123456789abcdef';
  const methods = (factor) => ({
    brightness_threshold: {reliable: true, factor, confidence: 0.9, annotated_file: null},
    brightness_edge: {reliable: true, factor: factor + 0.1, confidence: 0.9, annotated_file: null},
    bright_pixels: {reliable: true, factor: factor + 0.2, confidence: 0.9, annotated_file: null},
  });
  const hass = {
    locale: {language: 'en'},
    callWS: async (message) => {
      if (message.type.endsWith('/list')) return {entries: [{id: 'growth-entry', name: 'Dough', camera: 'camera.dough', active: false, log_level: 'INFO'}]};
      if (message.type.endsWith('/sessions')) return {sessions: []};
      if (message.type.endsWith('/frames')) return {frames: [], offset: 0, total: 0};
      if (message.type.endsWith('/logs')) return {records: []};
      return {};
    },
    callService: async () => {},
  };
  const panel = document.createElement('fermentation-timelapse-panel');
  panel.hass = hass;
  document.body.append(panel);
  await new Promise((resolve) => setTimeout(resolve, 20));
  panel.selected = 'growth-entry';
  panel.sessionId = sessionId;
  panel.activeTab = 'frames';
  panel.frameMode = 'vision';
  panel.growthData = {
    analysis_version: '1.0.0', status: 'complete', processed_frames: 2, total_frames: 2,
    frames: [
      {frame_id: 1, file: '1.jpg', time: '2026-12-03T08:00:00Z', elapsed_seconds: 0, methods: methods(1)},
      {frame_id: 2, file: '2.jpg', time: '2026-12-03T08:05:00Z', elapsed_seconds: 300, methods: methods(1.5)},
    ],
  };
  await panel.updateComplete;
  assert.equal(panel.shadowRoot.querySelectorAll('.growth-point').length, 6);
  assert.equal(panel.shadowRoot.querySelectorAll('.growth-line').length, 3);
  assert.match(panel.shadowRoot.querySelector('.growth-y-labels').textContent, /x1\.00/);
  assert.doesNotMatch(panel.shadowRoot.querySelector('.growth-y-labels').textContent, /x0\./);
  assert.match(panel.shadowRoot.querySelector('.growth-line').getAttribute('style'), /width:.*%;transform:rotate/);
  panel.remove();
});
