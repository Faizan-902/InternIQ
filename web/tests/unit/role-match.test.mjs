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

const resumeSource = await readFile(new URL('../../src/lib/resumeMatch.ts', import.meta.url), 'utf8');
const resumeModule = ts.transpileModule(resumeSource, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText.replace("'./roleMatch'", "'data:text/javascript;base64," + Buffer.from(outputText).toString('base64') + "'");
const { matchesResume } = await import(
  `data:text/javascript;base64,${Buffer.from(resumeModule).toString('base64')}`
);

test('résumé matches require relevant evidence and preferred location', () => {
  const profile = {
    skills: ['Java', 'Node.js', 'SQL', 'React'],
    rolesPreference: ['SDE Intern'],
    locationsPreference: ['Bengaluru', 'Remote'],
  };
  const item = {
    role: 'Software Engineering Intern',
    location: 'Bangalore, India',
    description: 'Use Node.js and SQL to build services.',
    eligible: 'UNKNOWN',
  };
  assert.deepEqual(matchesResume(item, profile), ['Node.js', 'SQL']);
  assert.deepEqual(matchesResume({ ...item, description: 'Use JavaScript and PostgreSQL.' }, profile), []);
  assert.deepEqual(matchesResume({ ...item, description: '', matchedSkills: ['Java'] }, profile), ['Java']);
  assert.deepEqual(matchesResume({ ...item, description: 'Java', evidence: ['Requirement quote: Required Java skills'] }, profile), ['Java']);
  assert.deepEqual(matchesResume({ ...item, role: 'Marketing Intern' }, profile), []);
  assert.deepEqual(matchesResume({ ...item, location: 'Remote (US only)' }, profile), []);
  assert.deepEqual(matchesResume({ ...item, location: 'New York, NY' }, profile), []);
  assert.deepEqual(matchesResume({ ...item, location: 'India', workMode: 'remote' }, profile), ['Node.js', 'SQL']);
  assert.deepEqual(matchesResume({ ...item, location: 'United States', workMode: 'remote' }, profile), []);
  assert.deepEqual(matchesResume({ ...item, location: 'India', workMode: 'onsite' }, profile), []);
  assert.deepEqual(matchesResume({ ...item, location: 'Remote' }, profile), ['Node.js', 'SQL']);
  assert.deepEqual(matchesResume({ ...item, availabilityStatus: 'closed' }, profile), []);
});
