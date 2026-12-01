import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/server/resumeSkills.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { extractSkillsFromText, extractProfileFromText } = await import(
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

test('extracts university/institution, standalone CGPA, degree, branch, and graduation year', () => {
  const resume = [
    'Mohd Faizan Khan',
    'faizan@example.edu',
    'Education',
    'S-VYASA University | Bengaluru',
    'B.Tech in Computer Science & Engineering, 2023 - 2027',
    'CGPA: 8.75',
    'Skills',
    'Python, TypeScript, Next.js, SQL',
    'Projects',
    'Built InternIQ portal with Next.js and LangGraph.',
  ].join('\n');

  const profile = extractProfileFromText(resume, 'faizan.pdf');
  assert.equal(profile.name, 'Mohd Faizan Khan');
  assert.equal(profile.email, 'faizan@example.edu');
  assert.equal(profile.institution, 'S-VYASA University');
  assert.equal(profile.degree, 'B.Tech');
  assert.equal(profile.branch, 'Computer Science & Engineering');
  assert.equal(profile.graduationYear, 2027);
  assert.equal(profile.gpa, 8.75);
  assert.equal(profile.gpaScale, 10);
  assert.deepEqual(profile.skills, ['Python', 'TypeScript', 'SQL', 'Next.js', 'LangGraph']);
  assert.equal(profile.projects?.length, 1);
});

test('extracts IIT/NIT style institution and 4.0 scale GPA', () => {
  const resume = [
    'Priya Nair',
    'Education',
    'IIT Bombay - B.Tech CSE, Class of 2026',
    '3.85 GPA',
  ].join('\n');

  const profile = extractProfileFromText(resume, 'priya.docx');
  assert.equal(profile.institution, 'IIT Bombay');
  assert.equal(profile.degree, 'B.Tech');
  assert.equal(profile.branch, 'Computer Science');
  assert.equal(profile.graduationYear, 2026);
  assert.equal(profile.gpa, 3.85);
  assert.equal(profile.gpaScale, 4);
});
