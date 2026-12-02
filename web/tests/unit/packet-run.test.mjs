import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/lib/packetRun.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const { reviewingRunForPacket } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('a paused run never owns an opportunity outside its generated packet batch', () => {
  const run = { status: 'awaiting_approval', packets: { selected: { cover_letter: 'Synthetic fixture' } } };
  assert.equal(reviewingRunForPacket('run', run, 'selected'), 'run');
  assert.equal(reviewingRunForPacket('run', run, 'another-result'), undefined);
});

test('completed, missing and inherited packet entries cannot route an edit to a run', () => {
  assert.equal(reviewingRunForPacket('run', { status: 'complete', packets: { selected: {} } }, 'selected'), undefined);
  assert.equal(reviewingRunForPacket('run', { status: 'awaiting_approval' }, 'selected'), undefined);
  assert.equal(reviewingRunForPacket('run', { status: 'awaiting_approval', packets: Object.create({ selected: {} }) }, 'selected'), undefined);
  assert.equal(reviewingRunForPacket(null, { status: 'awaiting_approval', packets: { selected: {} } }, 'selected'), undefined);
});
