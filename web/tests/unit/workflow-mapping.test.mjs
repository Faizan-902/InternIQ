import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

// Compile the pure adapter with the repository's TypeScript dependency; no server or credentials.
const source = await readFile(new URL('../../src/server/workflow/mapping.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { buildWorkflowPayload, buildOpportunitiesFromState, buildPacketsMap, deriveProfileId, mergeDiscoveredListings, mapSourceVerification } = await import(
  `data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`
);

test('source evidence preserves unknown/manual status and never asserts employer identity', () => {
  const evidence = { status: 'manual_unverified', reason: 'Manual import', checked_at: '2026-12-02T00:00:00Z', employer_identity_verified: false };
  assert.equal(mapSourceVerification(evidence).status, 'manual_unverified');
  assert.equal(mapSourceVerification({ ...evidence, employer_identity_verified: true }).employerIdentityVerified, false);
  assert.match(mapSourceVerification({ ...evidence, employer_identity_verified: true }).reason, /not adopted/);
  assert.equal(mapSourceVerification({ ...evidence, checked_at: 'invalid' }), undefined);
  assert.equal(mapSourceVerification({ ...evidence, status: 'matched' }), undefined);
  assert.equal(mapSourceVerification({ ...evidence, status: 'matched', digest: 'a'.repeat(64) }).status, 'matched');
});

test('posting corroboration and resolved link survive mapping without becoming employer identity', () => {
  const raw = { status: 'matched', reason: 'Synthetic ATS backlink', digest: 'a'.repeat(64), checked_at: '2026-12-03T00:00:00Z',
    employer_identity_verified: false, domain_binding_verified: true,
    domain_verification_evidence: ['Source-returned URL and exact posting backlink'], resolved_canonical_url: 'https://careers.example.com/job' };
  const result = mapSourceVerification(raw);
  assert.equal(result.domainBindingVerified, true);
  assert.deepEqual(result.domainVerificationEvidence, raw.domain_verification_evidence);
  assert.equal(result.resolvedCanonicalUrl, raw.resolved_canonical_url);
  assert.equal(result.employerIdentityVerified, false);
});

test('display rounding cannot reorder close Python ranking scores', () => {
  const listings = ['lower', 'higher'].map(id => ({ id, company: 'Synthetic', role: 'Intern', location: 'Remote', description: '', requiredSkills: [], eligibleYears: [], branches: [], deadlineDate: null, url: '', source: 'csv' }));
  const eligible = { lower: { verdict: 'eligible' }, higher: { verdict: 'eligible' } };
  const scores = { lower: { total_score: 0.801 }, higher: { total_score: 0.804 } };
  const result = buildOpportunitiesFromState(listings, eligible, {}, scores);
  assert.equal(result[0].matchScore, result[1].matchScore);
  assert.deepEqual(result.map(item => item.id), ['higher', 'lower']);
});

test('the authoritative graph ranking preserves its explicit tie order', () => {
  const listings = ['first-input', 'first-ranked'].map(id => ({ id, company: 'Synthetic', role: 'Intern', location: 'Remote', description: '', requiredSkills: [], eligibleYears: [], branches: [], deadlineDate: null, url: '', source: 'csv' }));
  const eligible = Object.fromEntries(listings.map(item => [item.id, { verdict: 'eligible' }]));
  const scores = Object.fromEntries(listings.map(item => [item.id, { total_score: 0.8 }]));
  assert.deepEqual(buildOpportunitiesFromState(listings, eligible, {}, scores, ['first-ranked', 'first-input']).map(item => item.id), ['first-ranked', 'first-input']);
});

test('high relevance for a review-needed role never changes its eligibility or outranks the eligible group', () => {
  const sources = ['eligible', 'review'].map(id => ({ id, company: 'Synthetic', role: 'Python Intern', location: 'India', description: 'Python', requiredSkills: ['Python'], eligibleYears: [], branches: [], deadlineDate: null, url: 'https://example.com/role', source: 'csv' }));
  const result = buildOpportunitiesFromState(sources, { eligible: { verdict: 'eligible' }, review: { verdict: 'unknown', reasons: ['Deadline missing'] } }, {},
    { eligible: { total_score: .75 }, review: { total_score: .95, matched_skills: ['Python'] } }, ['eligible']);
  assert.deepEqual(result.map(item => item.id), ['eligible', 'review']);
  assert.equal(result[1].eligible, 'UNKNOWN');
  assert.equal(result[1].scoreAvailable, true);
  assert.equal(result[1].matchScore, 95);
  assert.deepEqual(result[1].eligibilityReasons, ['Deadline missing']);
});

const profile = {
  name: 'Test Student',
  email: '',
  degree: 'B.Tech',
  graduationYear: 2027,
  skills: ['Python'],
  absentSkills: ['Java'],
  projects: ['Built a planner.'],
  rolesPreference: [],
  locationsPreference: [],
  profileConfirmed: true,
  resumeParsed: true,
  hardWorkMode: true,
  hardMinStipend: true,
  minStipend: 10000,
  workModesPreference: ['remote'],
};

const listing = {
  id: 'role',
  company: 'Example',
  role: 'Intern',
  location: '',
  description: '',
  requiredSkills: ['Python', 'Java', 'Rust'],
  requiredSkillWeights: { Python: 2 },
  eligibleYears: [2027],
  branches: [],
  deadlineDate: null,
  minGpa: 3,
  gpaScale: 4,
  stipend: 10000,
  workMode: 'remote',
  url: 'https://example.com/job',
  canonicalUrl: 'https://example.com/job',
  source: 'csv',
  sourceRecordId: 'csv-row-1',
  retrievedAt: '2026-12-01T00:00:00.000Z',
};

test('graph input retains explicit evidence and constraints without inventing project skills', () => {
  const payload = buildWorkflowPayload(profile, [listing], 'workspace');
  assert.deepEqual(payload.profile.absent_skills, ['Java']);
  assert.deepEqual(payload.profile.projects[0].skills_used, []);
  assert.equal(payload.preference.constraints.hard_work_mode, true);
  assert.equal(payload.preference.constraints.hard_min_stipend, true);
  assert.deepEqual(payload.listings[0].required_skill_weights, { Python: 2 });
  assert.equal(payload.listings[0].min_gpa_scale, 4);
  assert.equal(payload.listings[0].stipend, 10000);
  assert.equal(payload.listings[0].work_mode, 'remote');
});

test('explicitly unconfirmed profile overrides the legacy confirmation field', () => {
  const payload = buildWorkflowPayload({ ...profile, profileConfirmed: false, factsConfirmed: true }, [listing], 'workspace');
  assert.deepEqual(payload.profile.skills, []);
  assert.deepEqual(payload.profile.absent_skills, []);
  assert.deepEqual(payload.profile.education, []);
  assert.deepEqual(payload.profile.projects, []);
});

test('changed profile facts bind a run to a different profile revision', () => {
  assert.notEqual(deriveProfileId(profile, 'workspace'), deriveProfileId({ ...profile, skills: ['Rust'] }, 'workspace'));
  assert.notEqual(deriveProfileId(profile, 'workspace'), deriveProfileId(profile, 'other-workspace'));
});

test('graph output preserves score factors, unknown evidence, coverage and provenance', () => {
  const score = {
    total_score: 0.8,
    factor_scores: { skills: 1, semantic_fit: 0.5, preference_fit: null, deadline: null },
    weights_used: { skills: 0.5, semantic_fit: 0.5 },
    weights_version: 'ranker_v2',
    matched_skills: ['Python'],
    missing_skills: ['Java'],
    unknown_skills: ['Rust'],
    evidence_coverage: 0.5,
    semantic_backend: 'TF-IDF fallback',
    embedding_revision: null,
  };
  const [result] = buildOpportunitiesFromState([listing], { role: { verdict: 'eligible', reasons: [] } }, {}, { role: score });
  assert.equal(result.scoreAvailable, true);
  assert.deepEqual(result.unknownSkills, ['Rust']);
  assert.deepEqual(result.weightsUsed, score.weights_used);
  assert.deepEqual(result.factorScores, score.factor_scores);
  assert.equal(result.evidenceCoverage, 0.5);
  assert.equal(result.semanticBackend, 'TF-IDF fallback');
  assert.equal(result.sourceChecked, true);
  assert.equal(result.portalVerified, false);
  assert.equal(result.employerLegitimacyGuaranteed, false);
  assert.equal(result.sourceRecordId, 'csv-row-1');
  assert.equal(result.canonicalUrl, 'https://example.com/job');
});

test('review-only and risky results never display a ranked score', () => {
  for (const verdict of ['unknown', 'ineligible']) {
    const [result] = buildOpportunitiesFromState([listing], { role: { verdict } }, {}, { role: { total_score: 0.9 } });
    assert.equal(result.scoreAvailable, false);
    assert.equal(result.matchScore, 0);
  }
  const [result] = buildOpportunitiesFromState(
    [listing],
    { role: { verdict: 'eligible' } },
    { role: [{ code: 'fee', explanation: 'Fee request', evidence_snippet: 'Pay a fee', severity: 'high' }] },
    { role: { total_score: 0.9 } },
  );
  assert.equal(result.scoreAvailable, false);
  assert.equal(result.applyUrl, '');
  assert.equal(result.riskEvidence[0].evidence_snippet, 'Pay a fee');
});

test('packet mapping keeps generation provenance and unsupported-claim explanations', () => {
  const result = buildPacketsMap(
    {
      role: {
        tailored_resume_bullets: [],
        cover_letter: 'Unproven award.',
        generation_metadata: { backend: 'deterministic' },
        claims_audit_summary: {
          is_fully_grounded: false,
          audited_claims: [{ claim_text: 'Unproven award.', status: 'unsupported', supporting_facts: [] }],
        },
      },
    },
    'run',
  );
  assert.equal(result.role.generationMetadata.backend, 'deterministic');
  assert.deepEqual(result.role.audit, ['Unproven award.']);
  assert.equal(result.role.claims[0].status, 'unsupported');
  assert.equal(result.role.profileFactsVerified, false);
});

test('unknown score factors stay null instead of becoming fake zeroes', () => {
  const score = {
    total_score: 0.75,
    factor_scores: { skills: 0.8, semantic_fit: null, preference_fit: null, deadline: null },
    weights_used: { skills: 1.0 },
    weights_version: 'ranker_v2',
  };
  const [result] = buildOpportunitiesFromState([listing], { role: { verdict: 'eligible', reasons: [] } }, {}, { role: score });
  assert.equal(result.breakdown.technical, 80);
  assert.equal(result.breakdown.experience, null);
  assert.equal(result.breakdown.location, null);
});

test('mergeDiscoveredListings preserves newly discovered Python listings with provenance', () => {
  const merged = mergeDiscoveredListings([listing], [
    {
      listing_id: 'gh-stripe-999',
      source_id: 'greenhouse',
      source_record_id: '999',
      source_target: 'stripe',
      canonical_url: 'https://boards.greenhouse.io/stripe/jobs/999',
      title: 'Backend Intern',
      organization: 'Stripe',
      locations: ['Bengaluru'],
      required_skills: ['Python'],
      retrieved_at: '2026-12-02T00:00:00.000Z',
    },
  ]);
  assert.equal(merged.length, 2);
  assert.equal(merged[1].id, 'gh-stripe-999');
  assert.equal(merged[1].source, 'greenhouse');
  assert.equal(merged[1].sourceRecordId, '999');
  assert.equal(merged[1].sourceTarget, 'stripe');
  const [opportunity] = buildOpportunitiesFromState([merged[1]], {}, {}, {});
  assert.equal(opportunity.sourceTarget, 'stripe');
  assert.equal(buildWorkflowPayload(profile, [merged[1]], 'workspace').listings[0].source_target, 'stripe');
});

test('profile identity survives JSONB key ordering while binding facts and workspace', () => {
  const original = { name: 'Synthetic', skills: ['Python'], profileConfirmed: true,
    extractionMetadata: { provider: 'gemini', consent: { purpose: 'extraction', accepted: true } } };
  const restored = { extractionMetadata: { consent: { accepted: true, purpose: 'extraction' }, provider: 'gemini' },
    profileConfirmed: true, skills: ['Python'], name: 'Synthetic' };
  assert.equal(deriveProfileId(original, 'workspace-a'), deriveProfileId(restored, 'workspace-a'));
  assert.notEqual(deriveProfileId(original, 'workspace-a'), deriveProfileId(restored, 'workspace-b'));
  assert.notEqual(deriveProfileId(original, 'workspace-a'), deriveProfileId({ ...restored, skills: ['Rust'] }, 'workspace-a'));
});
