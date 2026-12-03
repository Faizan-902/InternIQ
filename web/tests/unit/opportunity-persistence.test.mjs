import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

async function compile(file, replacements = []) {
  const source = await readFile(new URL(file, import.meta.url), 'utf8');
  let text = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
  for (const [from, to] of replacements) text = text.replace(from, to);
  return `data:text/javascript;base64,${Buffer.from(text).toString('base64')}`;
}
const { opportunitySchema } = await import(await compile('../../src/server/engine.ts', [["from 'zod'", `from '${import.meta.resolve('zod')}'`]]));
const roleModule = await compile('../../src/lib/roleMatch.ts');
const { matchesResume } = await import(await compile('../../src/lib/resumeMatch.ts', [["from './roleMatch'", `from '${roleModule}'`]]));

test('workspace validation preserves remote-India relevance and source lifecycle metadata across JSON reload', () => {
  const profile = { skills: ['Python', 'JavaScript'], rolesPreference: ['SDE Intern'], locationsPreference: ['Bengaluru', 'Remote'] };
  const item = { id: 'live-remote-role', company: 'Synthetic Employer', role: 'Software Engineer Intern', location: 'India',
    description: 'Use Python and JavaScript.', workMode: 'remote', matchScore: 0, eligible: 'UNKNOWN', eligibilityReasons: ['Deadline unknown'],
    scamSignal: false, breakdown: { technical: null, experience: null, location: null }, missingSkills: [], matchedSkills: ['Python'],
    deadline: '', applyUrl: 'https://example.com/job', portalVerified: false, source: 'himalayas',
    retrievedAt: '2026-12-03T10:00:00Z', postingDate: '2026-12-01', lastCheckedAt: '2026-12-03T10:00:00Z',
    availabilityStatus: 'active', stipend: 12000, stipendCurrency: 'INR' };
  const restored = JSON.parse(JSON.stringify(opportunitySchema.parse(item)));
  assert.deepEqual(matchesResume(restored, profile), matchesResume(item, profile));
  assert.ok(matchesResume(restored, profile).length > 0);
  for (const key of ['workMode', 'postingDate', 'lastCheckedAt', 'availabilityStatus', 'stipend', 'stipendCurrency']) assert.equal(restored[key], item[key]);
  assert.deepEqual(matchesResume({ ...restored, availabilityStatus: 'closed' }, profile), []);
});
