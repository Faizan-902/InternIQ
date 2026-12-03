import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';
import { z } from 'zod';

const source = await readFile(new URL('../../src/server/feedback.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const load = new Function('z', 'readJson', 'RequestInputError', 'sameOrigin', 'getPythonBackendUrl', 'getWorkspaceContext', 'readBackendJson', 'fetch',
  compiled.replace(/^import .*;\n/gm, '').replace(/export /g, '') + '\nreturn handleRankingFeedback;');
class InputError extends Error { constructor(message, status) { super(message); this.status = status; } }
const origin = 'https://interniq.test';
const record = { id: 'fb_test', opportunityId: 'owned-role', label: 'good_match', reason: 'skills' };
function handler(fetcher, snapshot = { opportunities: [{ id: 'owned-role' }] }) {
  return load(z, request => request.json(), InputError, request => request.headers.get('origin') === origin,
    () => 'https://private.example', async () => ({ owner: { snapshot }, headers: { 'X-InternIQ-Workspace': 'private-scope' } }), response => response.json(), fetcher);
}
function request(body, requestOrigin = origin) {
  return new Request(`${origin}/api/feedback`, { method: 'POST', headers: { origin: requestOrigin, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}

test('feedback rejects cross-origin, unconfirmed and foreign-role writes before backend access', async () => {
  const run = handler(() => assert.fail('Rejected feedback reached the backend'));
  const input = { ...record, confirmed: true }; delete input.id;
  assert.equal((await run(request(input, 'https://other.example'))).status, 403);
  assert.equal((await run(request({ ...input, confirmed: false }))).status, 422);
  assert.equal((await run(request({ ...input, opportunityId: 'foreign-role' }))).status, 404);
});

test('feedback forwards only the validated payload with private scope and no redirect', async () => {
  const run = handler(async (url, options) => {
    assert.equal(url, 'https://private.example/api/feedback');
    assert.equal(options.headers['X-InternIQ-Workspace'], 'private-scope');
    assert.equal(options.redirect, 'error');
    assert.equal(options.cache, 'no-store');
    assert.deepEqual(JSON.parse(options.body), { opportunityId: 'owned-role', label: 'good_match', reason: 'skills', confirmed: true });
    return Response.json(record);
  });
  const result = await run(request({ opportunityId: 'owned-role', label: 'good_match', reason: 'skills', confirmed: true }));
  assert.equal(result.status, 200);
  assert.equal(result.headers.get('cache-control'), 'private, no-store');
  assert.deepEqual(await result.json(), record);
});

test('feedback restore accepts null and blocks a mismatched backend opportunity', async () => {
  const get = new Request(`${origin}/api/feedback?opportunityId=owned-role`);
  const empty = await handler(async url => { assert.match(url, /opportunity_id=owned-role$/); return Response.json(null); })(get);
  assert.equal(await empty.json(), null);
  const wrong = await handler(async () => Response.json({ ...record, opportunityId: 'foreign-role' }))(get);
  assert.equal(wrong.status, 503);
});
