import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/lib/roleMatch.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { matchesTargetRole } = await import(
  `data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`
);

test('target roles match title variants and reject incidental title words', () => {
  assert.equal(matchesTargetRole('Software Engineering Intern', ['SDE Intern']), true);
  assert.equal(matchesTargetRole('Machine Learning Intern', ['AI / ML Intern']), true);
  assert.equal(matchesTargetRole('Front-End Software Engineer Intern', ['Frontend Intern']), true);
  assert.equal(matchesTargetRole('Email Marketing Intern', ['AI Intern']), false);
  assert.equal(matchesTargetRole('Data Engineer Intern', ['Software Engineer Intern']), false);
});
