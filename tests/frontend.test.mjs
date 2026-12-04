import {test} from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';
const js=fs.readFileSync('custom_components/fermentation_timelapse/www/fermentation-timelapse.js','utf8');
test('compiled panel registers custom element',()=>assert.match(js,/fermentation-timelapse-panel/));
test('panel uses authenticated HA WebSocket actions for session controls',()=>{assert.match(js,/fermentation_timelapse\/list/);assert.match(js,/fermentation_timelapse\/action/);assert.match(js,/callWS/)});
test('panel has responsive layout and session actions',()=>{assert.match(js,/grid-template-columns/);assert.match(js,/generate_video/);assert.match(js,/capture/)});
test('panel supports an unsaved still preview and configurable rotation',()=>{assert.match(js,/preview_capture/);assert.match(js,/preview\.jpg/);assert.match(js,/rotation_degrees/);assert.match(js,/Rotate image/)});
test('panel fetches protected media with Home Assistant bearer authentication',()=>{assert.match(js,/Authorization: `Bearer/);assert.match(js,/downloadMedia/)});
test('panel exposes a per-session growth checkbox and the three analysis modes',()=>{assert.match(js,/Measure dough growth in this session/);assert.match(js,/Compare methods/);assert.match(js,/Brightness threshold/);assert.match(js,/Brightness edge/);assert.match(js,/Bright pixels/);assert.match(js,/fermentation_timelapse\/growth_analysis/)});
