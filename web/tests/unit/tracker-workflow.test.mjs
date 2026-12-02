import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

// Exercise the actual client function with injected HTTP/store dependencies.
const source = await readFile(new URL('../../src/lib/api/tracker.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const functionBody = outputText.replace(/^import .*;\n/gm, '').replace(/export /g, '');
const load = new Function('api', 'flushWorkspace', 'useAppStore', 'requestPacket', 'submitRunDecision', functionBody + '\nreturn recordDecision;');
const packet = { opportunityId: 'selected', tailoredBullets: ['Python'], coverLetter: 'Synthetic fixture' };

for (const [status, action] of [['Packet Approved', 'save_draft'], ['Applied', 'update_tracker']]) {
  test(`${status} uses the reviewed packet's durable run, never the stateless tracker endpoint`, async () => {
    const commands = [];
    const verified = { ...packet, profileFactsVerified: true, runId: 'selected-run', version: 2 };
    const record = { opportunityId: 'selected', status };
    const recordDecision = load(() => assert.fail('Stateless approval requested'), async () => {},
      { getState: () => ({ updatePacket: value => commands.push(value) }) },
      async (id, edits) => { assert.equal(id, 'selected'); assert.equal(edits.coverLetter, packet.coverLetter); return verified; },
      async command => { commands.push(command); return { trackerRecord: record }; });
    assert.deepEqual(await recordDecision('selected', status, packet), record);
    assert.deepEqual(commands[1], { runId: 'selected-run', opportunityId: 'selected', decision: 'approve', action, packetVersion: 2 });
  });
}

test('unsupported claims cannot submit an approval command from tracker status controls', async () => {
  const recordDecision = load(() => assert.fail('Stateless approval requested'), async () => {},
    { getState: () => ({ updatePacket: () => {} }) }, async () => ({ ...packet, runId: 'run', profileFactsVerified: false }),
    () => assert.fail('Unverified approval submitted'));
  await assert.rejects(recordDecision('selected', 'Applied', packet), /Unsupported or unreviewed claims/);
  await assert.rejects(recordDecision('selected', 'Packet Approved'), /Review a packet/);
});

test('missing durable tracker confirmation is not reported as success', async () => {
  const recordDecision = load(() => assert.fail('Stateless approval requested'), async () => {},
    { getState: () => ({ updatePacket: () => {} }) }, async () => ({ ...packet, runId: 'run', profileFactsVerified: true }),
    async () => ({ status: 'approval_expired' }));
  await assert.rejects(recordDecision('selected', 'Applied', packet), /did not confirm a tracker record/);
});
