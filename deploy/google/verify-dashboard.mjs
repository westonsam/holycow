// Public dashboard integration check. Creates one synthetic prepared-results
// job; does not send messages or change observation reviews.
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';

const origin = new URL(process.argv[2] || 'https://holycow-herd-monitor.freebream261.chatgpt.site').origin;
async function request(path, options = {}) {
  return fetch(origin + path, { ...options, redirect: 'error', signal: AbortSignal.timeout(100_000) });
}
const notifications = await request('/api/notifications/status');
assert.equal(notifications.status, 200, 'Dashboard notification connection failed');
assert.equal((await notifications.json()).data.health.ready, true);
console.log('PASS: dashboard notification status reaches Cloud Run.');

const body = { assetId: 'scene-flight', mode: 'precomputed', requestId: randomUUID().replaceAll('-', '') };
const options = { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin }, body: JSON.stringify(body) };
const rejected = await request('/api/demo-flight/jobs', { ...options, headers: { ...options.headers, Origin: 'https://foreign.example' } });
assert.equal(rejected.status, 403, 'Foreign-origin writes must be rejected');
const created = await request('/api/demo-flight/jobs', options);
assert.equal(created.status, 200, 'Dashboard job creation failed');
let job = (await created.json()).data;
assert.match(job.id, /^[a-f0-9]{32}$/);
for (let attempt = 0; attempt < 60 && ['queued', 'running'].includes(job.state); attempt++) {
  await new Promise(resolve => setTimeout(resolve, 3000));
  const response = await request('/api/demo-flight/jobs/' + job.id);
  assert.equal(response.status, 200);
  job = (await response.json()).data;
}
assert.equal(job.state, 'completed', 'Prepared-results task did not complete');
assert.ok(job.result.frames.length, 'Prepared result is empty');
const reloaded = await request('/api/demo-flight/jobs/' + job.id);
assert.equal((await reloaded.json()).data.state, 'completed');
console.log('PASS: public dashboard job completed through Cloud Tasks and persisted in Supabase.');
const video = await request('/api/demo-flight/assets/scene-video', { headers: { Range: 'bytes=0-31' } });
assert.equal(video.status, 206, 'Video seeking failed');
assert.equal((await video.arrayBuffer()).byteLength, 32);
console.log('PASS: private video is available through the dashboard with HTTP seeking.');
console.log('PASS: foreign-origin writes rejected. No Telegram messages sent.');
