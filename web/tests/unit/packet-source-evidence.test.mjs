import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

async function load(path) {
  const source = await readFile(new URL(path, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
  const compiled = outputText.replace("from 'zod'", `from '${import.meta.resolve('zod')}'`);
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`);
}
const { tailoredPacketSchema } = await load('../../src/server/engine.ts');
const { sealPacket, validPacketSeal } = await load('../../src/server/packetSeal.ts');

test('production service-key configuration seals packets without the legacy engine override', () => {
  const keys = ['INTERNIQ_PACKET_SIGNING_SECRET', 'INTERNIQ_ENGINE_SECRET', 'INTERNIQ_BACKEND_API_KEY'];
  const previous = Object.fromEntries(keys.map(key => [key, process.env[key]]));
  try {
    for (const key of keys) delete process.env[key];
    process.env.INTERNIQ_BACKEND_API_KEY = 'synthetic-service-secret-not-a-real-key-123456789';
    const packet = { opportunityId: 'fixture', tailoredBullets: ['Python'], coverLetter: 'Synthetic fixture', profileFactsVerified: true, approved: false };
    const sealed = sealPacket('owner', {}, {}, packet);
    assert.equal(validPacketSeal('owner', {}, {}, sealed), true);
    assert.equal(validPacketSeal('other-owner', {}, {}, sealed), false);
    process.env.INTERNIQ_BACKEND_API_KEY = 'synthetic-rotated-service-secret-123456789';
    assert.equal(validPacketSeal('owner', {}, {}, sealed), false);
  } finally {
    for (const key of keys) {
      if (previous[key] === undefined) delete process.env[key];
      else process.env[key] = previous[key];
    }
  }
});

test('source evidence survives workspace packet validation and is bound into its seal', () => {
  const previous = process.env.INTERNIQ_ENGINE_SECRET;
  process.env.INTERNIQ_ENGINE_SECRET = 'synthetic-test-only-engine-secret-123456789';
  try {
    const sourceVerification = { status: 'manual_unverified', reason: 'Source not checked', checkedAt: '2026-12-02T00:00:00Z', employerIdentityVerified: false,
      domainBindingVerified: true, domainVerificationEvidence: ['Synthetic posting backlink'], resolvedCanonicalUrl: 'https://careers.example.com/job' };
    const raw = { opportunityId: 'one', tailoredBullets: ['Python'], coverLetter: 'Synthetic fixture', profileFactsVerified: true, approved: false, sourceVerification };
    const sealed = sealPacket('owner', {}, {}, raw);
    const saved = tailoredPacketSchema.parse(sealed);
    assert.deepEqual(saved.sourceVerification, sourceVerification);
    assert.equal(validPacketSeal('owner', {}, {}, saved), true);
    assert.equal(validPacketSeal('owner', {}, {}, { ...saved, sourceVerification: { ...sourceVerification, status: 'matched' } }), false);
    assert.equal(validPacketSeal('owner', {}, {}, { ...saved, sourceVerification: { ...sourceVerification, domainBindingVerified: false } }), false);
    assert.throws(() => tailoredPacketSchema.parse({ ...sealed, sourceVerification: { ...sourceVerification, employerIdentityVerified: true } }));
  } finally {
    if (previous === undefined) delete process.env.INTERNIQ_ENGINE_SECRET;
    else process.env.INTERNIQ_ENGINE_SECRET = previous;
  }
});
