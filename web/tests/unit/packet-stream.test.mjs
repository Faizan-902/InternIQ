import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/lib/api/packetStream.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const { readPacketStream } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
const event = value => `data: ${JSON.stringify(value)}\n\n`;
const response = chunks => new Response(new ReadableStream({ start(controller) {
  chunks.forEach(chunk => controller.enqueue(new TextEncoder().encode(chunk)));
  controller.close();
} }));

test('fragmented worker events return only the selected packet with its own reviewing run', async () => {
  const packet = { opportunityId: 'selected', runId: 'packet-run', coverLetter: 'Synthetic test' };
  const text = event({ step: '00 QUEUED' }) + event({ status: 'awaiting_approval', packets: { selected: packet } });
  const observed = [];
  assert.deepEqual(await readPacketStream(response([text.slice(0, 11), text.slice(11, 67), text.slice(67)]), 'selected', item => observed.push(item)), packet);
  assert.equal(observed.length, 2);
});

test('missing, mismatched or unowned packet cannot masquerade as a durable review', async () => {
  for (const packet of [undefined, { opportunityId: 'other', runId: 'run' }, { opportunityId: 'selected' }]) {
    await assert.rejects(readPacketStream(response([event({ status: 'awaiting_approval', packets: { selected: packet } })]), 'selected', () => {}), /No reviewable packet/);
  }
});

test('worker failures and oversized event records fail closed', async () => {
  await assert.rejects(readPacketStream(response([event({ error: 'Provider unavailable' })]), 'selected', () => {}), /Provider unavailable/);
  await assert.rejects(readPacketStream(response(['x'.repeat(2_000_001)]), 'selected', () => {}), /size limit/);
});
