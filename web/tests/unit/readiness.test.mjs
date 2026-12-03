import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/server/readiness.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const { backendReadiness } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('HTTP 200 with degraded or malformed backend evidence is not healthy', () => {
  for (const body of [null, {}, { status: 'degraded', ready: false }, { status: 'healthy' }, { status: 'healthy', ready: 'true' }, { ready: true }]) {
    assert.equal(backendReadiness(true, body), false);
  }
  assert.equal(backendReadiness(false, { status: 'healthy', ready: true }), false);
  assert.equal(backendReadiness(true, { status: 'healthy', ready: true }), true);
});
