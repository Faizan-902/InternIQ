import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const compile = text => ts.transpileModule(text, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const dataUrl = text => `data:text/javascript;base64,${Buffer.from(text).toString('base64')}`;
const urlHelper = dataUrl(compile(await readFile(new URL('../../src/server/applicationUrl.ts', import.meta.url), 'utf8')));
const htmlHelper = dataUrl(compile(await readFile(new URL('../../src/server/publicHtml.ts', import.meta.url), 'utf8')).replace("'./applicationUrl'", JSON.stringify(urlHelper)));
const source = compile(await readFile(new URL('../../src/server/atsVerification.ts', import.meta.url), 'utf8'))
  .replace("'zod'", JSON.stringify(import.meta.resolve('zod')))
  .replace("'./applicationUrl'", JSON.stringify(urlHelper))
  .replaceAll("'./publicHtml'", JSON.stringify(htmlHelper));
const { inspectAtsListing, resolveAtsReference, resolveAggregatorToOriginalUrl } = await import(dataUrl(source));
const id = '01234567-89ab-cdef-0123-456789abcdef';
const gh = 'https://job-boards.greenhouse.io/synthetic/jobs/123';
const lever = `https://jobs.lever.co/synthetic/${id}`;
const ghJob = { id: 123, title: 'Python Intern', company_name: 'Synthetic Employer', absolute_url: gh, content: '<p>Python tools</p>' };

test('only documented exact ATS paths map to fixed read-only API origins', () => {
  assert.equal(resolveAtsReference(gh).api, 'https://boards-api.greenhouse.io/v1/boards/synthetic/jobs/123');
  assert.equal(resolveAtsReference(lever + '/apply').api, `https://api.lever.co/v0/postings/synthetic/${id}?mode=json`);
  assert.equal(resolveAtsReference(lever.replace('jobs.lever.co', 'jobs.eu.lever.co')).api, `https://api.eu.lever.co/v0/postings/synthetic/${id}?mode=json`);
});

test('unsafe or unsupported destinations never reach the network', async () => {
  for (const value of [gh.replace('https:', 'http:'), gh.replace('://', '://user:pass@'), gh.replace('.io/', '.io:444/'),
    gh + '/extra', gh.replace('/synthetic/', '/%2e%2e/'), 'https://127.0.0.1/job', 'https://example.com/jobs/1',
    'https://jobs.lever.co/synthetic/' + '-'.repeat(36), lever + '/other', 'not a url']) {
    const result = await inspectAtsListing(value, () => assert.fail(`Unexpected egress for ${value}`));
    assert.equal(result.status, 'unknown');
    assert.equal(result.employerIdentityVerified, false);
  }
});

for (const status of [0, 403, 404, 410, 429, 500]) {
  test(`HTTP ${status} cannot be reported as closure or active employment`, async () => {
    const result = await inspectAtsListing(gh, async () => ({ ok: false, status, rateLimited: status === 429, error: 'Private upstream detail must not be echoed' }));
    assert.equal(result.status, 'unknown');
    assert.equal(result.httpStatus, status);
    assert.equal(result.job, undefined);
    assert.doesNotMatch(result.reason, /Private upstream/);
  });
}

test('thrown transport errors remain sanitized unknown availability', async () => {
  const result = await inspectAtsListing(gh, async () => { throw new Error('private token'); });
  assert.equal(result.status, 'unknown');
  assert.doesNotMatch(result.reason, /private token/);
});

test('valid Greenhouse record returns source-provided link and does not verify employer identity', async () => {
  const result = await inspectAtsListing(gh, async (url, timeout, maxBytes) => {
    assert.equal(url, resolveAtsReference(gh).api);
    assert.equal(timeout, 3500); assert.equal(maxBytes, 256000);
    return { ok: true, data: ghJob };
  });
  assert.equal(result.status, 'active');
  assert.equal(result.canonicalUrl, ghJob.absolute_url);
  assert.equal(result.job.company, 'Synthetic Employer');
  assert.equal(result.job.description, 'Python tools');
  assert.equal(result.employerIdentityVerified, false);
});

test('malformed or mismatched source payloads never become verified records', async () => {
  for (const data of [{}, { ...ghJob, id: 124 }, { ...ghJob, title: '' }, { ...ghJob, absolute_url: undefined },
    { ...ghJob, absolute_url: 'http://example.com/job' }, { ...ghJob, absolute_url: gh.replace('/123', '/124') },
    { ...ghJob, absolute_url: gh.replace('synthetic', 'another-employer') }]) {
    const result = await inspectAtsListing(gh, async () => ({ ok: true, data }));
    assert.equal(result.status, 'unknown');
    assert.equal(result.job, undefined);
  }
});

test('custom Greenhouse careers links retain source provenance without domain ownership claims', async () => {
  const result = await inspectAtsListing(gh, async () => ({ ok: true, data: { ...ghJob, absolute_url: 'https://careers.example.com/?gh_jid=123' } }));
  assert.equal(result.status, 'active');
  assert.equal(result.employerIdentityVerified, false);
  assert.match(result.reason, /custom-domain ownership/);
});

test('saved custom URLs require matching explicit Greenhouse board context', async () => {
  const custom = 'https://careers.example.com/roles/123?gh_jid=123';
  const context = { source: 'greenhouse', sourceTarget: 'synthetic', sourceRecordId: '123' };
  const fetch = async url => {
    assert.equal(url, resolveAtsReference(gh).api);
    return { ok: true, data: { ...ghJob, absolute_url: custom } };
  };
  const result = await inspectAtsListing(custom, fetch, context);
  assert.equal(result.status, 'active');
  assert.equal(result.job.sourceTarget, 'synthetic');
  assert.equal(result.employerIdentityVerified, false);
  assert.equal((await inspectAtsListing(custom + '4', fetch, context)).status, 'unknown');
  assert.equal((await inspectAtsListing(custom, () => assert.fail('No context egress'))).status, 'unknown');
  assert.equal((await inspectAtsListing(gh, () => assert.fail('Conflicting context egress'), { ...context, sourceTarget: 'other' })).status, 'unknown');
});

test('Lever requires its matching hostedUrl, not an invented or unrelated application URL', async () => {
  const data = { id, text: 'Data Intern', hostedUrl: lever, descriptionPlain: 'SQL tools' };
  assert.equal((await inspectAtsListing(lever + '/apply', async () => ({ ok: true, data }))).status, 'active');
  for (const hostedUrl of [undefined, 'https://example.com/apply', lever.replace('synthetic', 'other'), lever.replace('jobs.lever.co', 'jobs.eu.lever.co')]) {
    assert.equal((await inspectAtsListing(lever, async () => ({ ok: true, data: { ...data, hostedUrl } }))).status, 'unknown');
  }
});

test('custom Greenhouse domain binds two-way with ?gh_jid= and corroborates posting without claiming employer identity', async () => {
  const customUrl = 'https://careers.synthetic.io/openings?gh_jid=123';
  const ref = resolveAtsReference(customUrl, { customDomains: { 'careers.synthetic.io': 'synthetic' } });
  assert.equal(ref?.api, 'https://boards-api.greenhouse.io/v1/boards/synthetic/jobs/123');
  assert.equal(ref?.customHost, 'careers.synthetic.io');

  const verified = await inspectAtsListing(
    customUrl,
    async () => ({ ok: true, data: { ...ghJob, absolute_url: customUrl } }),
    {
      customDomains: { 'careers.synthetic.io': 'synthetic' },
      fetchHtml: async () => ({
        ok: true,
        status: 200,
        finalUrl: customUrl,
        text: '<script src="https://boards.greenhouse.io/embed/job_app?for=synthetic&amp;token=123"></script><div>gh_jid=123</div>',
      }),
    },
  );
  assert.equal(verified.status, 'active');
  assert.equal(verified.employerIdentityVerified, false);
  assert.equal(verified.domainBindingVerified, true);
  assert.ok(verified.domainVerificationEvidence?.some((item) => item.includes('careers.synthetic.io')));

  const rejected = await inspectAtsListing(
    customUrl,
    async () => ({ ok: true, data: { ...ghJob, absolute_url: customUrl } }),
    {
      customDomains: { 'careers.synthetic.io': 'synthetic' },
      fetchHtml: async () => ({
        ok: true,
        status: 200,
        finalUrl: customUrl,
        text: '<html><body>Unrelated career site without Greenhouse embed</body></html>',
      }),
    },
  );
  assert.equal(rejected.employerIdentityVerified, false);
});

test('aggregator URL resolution strips tracking params and resolves direct employer links', async () => {
  const res = await resolveAggregatorToOriginalUrl(
    'https://www.adzuna.in/land/ad/123?utm_source=test',
    async () => ({ ok: true, status: 200, finalUrl: `${gh}?utm_medium=agg`, text: '<html></html>' }),
  );
  assert.equal(res.isAggregator, true);
  assert.equal(res.verifiedOriginal, true);
  assert.equal(res.resolvedUrl, gh);

  const stuck = await resolveAggregatorToOriginalUrl(
    'https://www.adzuna.in/land/ad/456',
    async () => ({ ok: true, status: 200, finalUrl: 'https://www.adzuna.in/details/456', text: '<html></html>' }),
  );
  assert.equal(stuck.verifiedOriginal, false);
});

test('bare IDs, lookalike hosts, wrong records and redirected pages cannot corroborate a posting', async () => {
  const custom = 'https://careers.synthetic.io/job?gh_jid=123';
  for (const html of ['gh_jid=123', '<a href="https://evilgreenhouse.io/synthetic/jobs/123">Apply</a>',
    '<a href="https://boards.greenhouse.io/synthetic/jobs/1234">Apply</a>',
    '<script>const src="https://boards.greenhouse.io/synthetic/jobs/123";</script>']) {
    const result = await inspectAtsListing(custom, async () => ({ ok: true, data: { ...ghJob, absolute_url: custom } }), {
      customDomains: { 'careers.synthetic.io': 'synthetic' },
      fetchHtml: async () => ({ ok: true, status: 200, finalUrl: custom, text: html }),
    });
    assert.equal(result.domainBindingVerified, false);
    assert.equal(result.employerIdentityVerified, false);
  }
  const redirected = await inspectAtsListing(custom, async () => ({ ok: true, data: { ...ghJob, absolute_url: custom } }), {
    customDomains: { 'careers.synthetic.io': 'synthetic' },
    fetchHtml: async () => ({ ok: true, status: 200, finalUrl: 'https://other.example.com/', text: `<a href="${gh}">Apply</a>` }),
  });
  assert.equal(redirected.domainBindingVerified, false);
});

test('arbitrary non-aggregator redirects do not become verified original employer URLs', async () => {
  const result = await resolveAggregatorToOriginalUrl('https://www.adzuna.in/land/ad/123',
    async () => ({ ok: true, status: 200, finalUrl: 'https://unreviewed.example.com/job', text: '' }));
  assert.equal(result.verifiedOriginal, false);
  const inspection = await inspectAtsListing('https://www.adzuna.in/land/ad/123', () => assert.fail('Unconfigured provider egress'), {
    source: 'adzuna', fetchHtml: () => assert.fail('Unconfigured redirect probe'),
  });
  assert.equal(inspection.status, 'unknown');
});
