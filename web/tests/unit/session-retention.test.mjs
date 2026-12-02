import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';
import { migrationStatements } from '../../scripts/migration-statements.mjs';

async function load(file) {
  const source = await readFile(new URL(file, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
  return import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
}
const { expiryHeader } = await load('../../src/server/sessionExpiry.ts');
const { validCronAuthorization, cleanExpiredSessions } = await load('../../src/server/retentionPolicy.ts');

test('database expiry header is bounded, rounded down and never accepts missing or expired values', () => {
  assert.equal(expiryHeader(1001.9, 1000), '1001');
  for (const value of [undefined, null, '', NaN, Infinity, 1000, 999, 1000 + 31 * 86400]) assert.throws(() => expiryHeader(value, 1000));
});

test('cron requires a strong configured bearer secret', () => {
  const key = 'synthetic-only-secret-12345678901234567890';
  assert.equal(validCronAuthorization(`Bearer ${key}`, key), true);
  for (const header of [null, key, 'Bearer wrong', `Bearer ${key} `]) assert.equal(validCronAuthorization(header, key), false);
  assert.equal(validCronAuthorization('Bearer x', 'x'), false);
  assert.equal(validCronAuthorization('Bearer undefined', undefined), false);
});

test('migration preserves the complete PostgreSQL function as one statement', async () => {
  const source = await readFile(new URL('../../migrations/003_fixed_session_expiry.sql', import.meta.url), 'utf8');
  const statements = migrationStatements(source);
  assert.equal(statements.length, 2);
  assert.match(statements[0], /END;\s*\$\$;/);
  assert.match(statements[1], /CREATE OR REPLACE TRIGGER/);
});

test('backend failure retains frontend retry target while successful cleanup deletes in order', async () => {
  const first = 'a'.repeat(64), second = 'b'.repeat(64);
  const order = [];
  const result = await cleanExpiredSessions([{ id: first, expiry: 1 }, { id: second, expiry: 1 }], {
    now: () => 2000,
    eraseBackend: async id => { order.push(`backend:${id}`); return id === second; },
    eraseFrontend: async id => { order.push(`frontend:${id}`); return true; },
  });
  assert.deepEqual(result, { scanned: 2, deleted: 1, failed: 1, deferred: 0 });
  assert.deepEqual(order, [`backend:${first}`, `backend:${second}`, `frontend:${second}`]);
});

test('live rows, malformed identities and exhausted budgets never trigger erasure', async () => {
  let calls = 0;
  const result = await cleanExpiredSessions([{ id: 'a'.repeat(64), expiry: 3 }, { id: 'bad', expiry: 1 }, { id: 'c'.repeat(64), expiry: 1 }], {
    now: () => 2000, budgetMs: 1,
    eraseBackend: async () => { calls++; return true; }, eraseFrontend: async () => true,
  });
  assert.equal(calls, 0);
  assert.deepEqual(result, { scanned: 3, deleted: 0, failed: 0, deferred: 3 });
});
