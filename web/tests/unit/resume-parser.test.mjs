import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/server/resumeSkills.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { extractSkillsFromText } = await import(
  `data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`
);

test('does not extract Go, Swift, or Rust from normal English prose', () => {
  const resume = [
    'Aarav Sharma',
    'Summary',
    'Ready to go and deliver swift results on go-to-market tooling without rust.',
    'Skills',
    'Python, React, SQL, Git',
    'Projects',
    'Built a portal where users go through internship listings.',
  ].join('\n');

  const skills = extractSkillsFromText(resume);
  assert.deepEqual(skills, ['Python', 'SQL', 'React', 'Git']);
  assert.equal(skills.includes('Go'), false);
  assert.equal(skills.includes('Swift'), false);
  assert.equal(skills.includes('Rust'), false);
});

test('extracts Go, Swift, and Rust when explicitly listed in Skills or as Golang', () => {
  const resume = [
    'Technical Skills: Python, Go, Swift, Rust, Docker',
    'Projects',
    'Built microservices in Golang and Docker.',
  ].join('\n');

  const skills = extractSkillsFromText(resume);
  assert.ok(skills.includes('Go'));
  assert.ok(skills.includes('Swift'));
  assert.ok(skills.includes('Rust'));
  assert.ok(skills.includes('Python'));
  assert.ok(skills.includes('Docker'));
});

test('does not match skills inside URLs or email addresses', () => {
  const resume = [
    'Contact: go.dev@example.com',
    'Portfolio: https://github.com/user/rust-docker-demo',
    'Skills: Python, SQL',
  ].join('\n');

  const skills = extractSkillsFromText(resume);
  assert.deepEqual(skills, ['Python', 'SQL']);
});
