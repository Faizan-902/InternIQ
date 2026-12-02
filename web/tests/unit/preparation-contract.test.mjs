import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/features/preparation/types.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const compiled = outputText.replace("from 'zod'", `from '${import.meta.resolve('zod')}'`);
const { assessmentSchema, preparationSessionSchema, topicSchema } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`);

const assessment = {
  question_id: 'q1', judgments: [{ criterion_id: 'q1_c1', verdict: 'uncertain', answer_quote: null }, { criterion_id: 'q1_c2', verdict: 'uncertain', answer_quote: null }],
  score_percent: null, evaluated_criteria: 0, total_criteria: 2, met: 0, partial: 0, not_demonstrated: 0, uncertain: 2,
  evidence_coverage: 0, next_steps: ['Practice the stated criterion'], metadata: { actual_model: 'contract-only' }, notice: 'Advisory',
};

test('unknown skill evidence is distinct from explicit absence and confirmed presence', () => {
  for (const status of ['unknown','explicitly_absent','confirmed']) {
    assert.equal(topicSchema.parse({ topic_id: 't', skill: 'Python', evidence_status: status, origin: 'role_requirement' }).evidence_status, status);
  }
  assert.equal(topicSchema.safeParse({ topic_id: 't', skill: 'Python', evidence_status: 'missing', origin: 'role_requirement' }).success, false);
});

test('uncertain assessments retain no score and expose raw counts', () => {
  const parsed = assessmentSchema.parse(assessment);
  assert.equal(parsed.score_percent, null);
  assert.equal(parsed.evaluated_criteria, 0);
  assert.equal(parsed.uncertain, 2);
  assert.equal(assessmentSchema.safeParse({ ...assessment, score_percent: 101 }).success, false);
  assert.equal(assessmentSchema.safeParse({ ...assessment, score_percent: '95' }).success, false);
});

test('session contract rejects a missing plan pretending to contain generated questions', () => {
  assert.equal(preparationSessionSchema.safeParse({ session_id: 'prep_test', status: 'ready', listing_id: 'job', plan: { questions: [] }, assessments: {}, created_at: 1, expires_at: 2 }).success, false);
});

const urlSource = await readFile(new URL('../../src/server/applicationUrl.ts', import.meta.url), 'utf8');
const urlCompiled = ts.transpileModule(urlSource, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { isPublicApplicationReference } = await import(`data:text/javascript;base64,${Buffer.from(urlCompiled).toString('base64')}`);
test('application references preserve public source URLs and reject local or credential-bearing URLs', () => {
  assert.equal(isPublicApplicationReference('https://boards.greenhouse.io/cloudflare/jobs/8199958'), true);
  for (const value of [undefined,'','http://example.com/job','https://127.0.0.1/private','https://evil@127.0.0.1/private','https://service.local/job','https://2130706433/private']) {
    assert.equal(isPublicApplicationReference(value), false);
  }
});
