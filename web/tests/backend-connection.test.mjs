import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const source = readFileSync(new URL('../server/control/backend.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText;
function connection(env) {
  let laptopCalls = 0;
  const exports = {};
  class ControlError extends Error {
    constructor(code, message, status) { super(message); this.code = code; this.status = status; }
  }
  vm.runInNewContext(javascript, {
    exports, URL,
    require(name) {
      if (name === 'cloudflare:workers') return { env };
      if (name === './laptop') return { requireLaptop: async () => { laptopCalls++; return { url: 'https://laptop.example', token: 'laptop' }; } };
      if (name === './monitoring-service') return { ControlError };
      throw new Error('Unexpected dependency');
    },
  });
  return { resolve: exports.requireBackend, laptopCalls: () => laptopCalls };
}
const token = 'test_gateway_credential_01234567890123456789';

test('permanent cloud configuration bypasses expiring laptop registration', async () => {
  const backend = connection({ HOLYCOW_CLOUD_URL: 'https://holycow-backend.example.run.app/', HOLYCOW_GATEWAY_TOKEN: token });
  const result = await backend.resolve();
  assert.equal(result.url, 'https://holycow-backend.example.run.app');
  assert.equal(result.token, token);
  assert.equal(backend.laptopCalls(), 0);
});

test('unconfigured cloud preserves the existing laptop connection', async () => {
  const backend = connection({});
  assert.equal((await backend.resolve()).url, 'https://laptop.example');
  assert.equal(backend.laptopCalls(), 1);
});

test('invalid or partial cloud configuration fails without fallback or credential disclosure', async () => {
  for (const env of [
    { HOLYCOW_CLOUD_URL: 'https://service.run.app' },
    { HOLYCOW_GATEWAY_TOKEN: token },
    ...['http://service.run.app', 'https://service.run.app.evil.example',
      'https://service.run.app/path', 'https://service.run.app?token='+token,
      'https://user:password@service.run.app'].map(url => ({ HOLYCOW_CLOUD_URL: url, HOLYCOW_GATEWAY_TOKEN: token })),
    { HOLYCOW_CLOUD_URL: 'https://service.run.app', HOLYCOW_GATEWAY_TOKEN: 'short' },
  ]) {
    const backend = connection(env);
    await assert.rejects(backend.resolve(), error => error.status === 503 && !error.message.includes(token));
    assert.equal(backend.laptopCalls(), 0);
  }
});
