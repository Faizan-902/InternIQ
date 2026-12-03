/** Real Next.js + real Python + disposable PostgreSQL, via a test-only SQL bridge.
 * No hosted SQL/model credentials are used. Offline extraction is explicit.
 * SQL transport shape follows @neondatabase/serverless 1.2.2; this does not prove
 * hosted Neon's transport, privileges or availability.
 */
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import { createWriteStream } from 'node:fs';
import { mkdtemp, mkdir, readFile, writeFile } from 'node:fs/promises';
import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import { userInfo } from 'node:os';
import { parseEnv } from 'node:util';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import pg from 'pg';
import { PDFDocument, StandardFonts } from 'pdf-lib';
import { migrationStatements } from './migration-statements.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));
const web = path.join(root, 'web');
const scratch = await mkdtemp('/tmp/interniq-combined-');
const data = path.join(scratch, 'data'), sockets = path.join(scratch, 'socket');
await mkdir(sockets);
const children = [], logs = [];
let pgStarted = false, pool, bridge;
const checks = [];
const hostedMode = process.argv.includes('--hosted');
const hostedSettings = {};
if (hostedMode) {
  const values = parseEnv(await readFile(path.join(root, '.env'), 'utf8'));
  if (values.LLM_PROVIDER !== 'gemini' || !values.GEMINI_API_KEY || !values.LLM_MODEL) {
    throw new Error('Hosted verification requires private Gemini configuration in the project .env');
  }
  for (const key of ['GEMINI_API_KEY', 'LLM_MODEL']) hostedSettings[key] = values[key];
  Object.assign(hostedSettings, { LLM_PROVIDER: 'gemini', INTERNIQ_RUNTIME_MODE: 'production',
    LLM_MAX_OUTPUT_TOKENS: '2400', LLM_TIMEOUT_SECONDS: '30' });
}
const verifyOps = process.argv.includes('--verify-ops');
const verifySourceFreshness = process.argv.includes('--verify-source-freshness') || verifyOps;
const verifyAts = process.argv.includes('--verify-ats') || verifySourceFreshness;
let sourceRevision = 'initial';
const atsRequests = [];
const syntheticDsn = 'postgresql://synthetic@ep-test.interniq.invalid/postgres';
const serviceKey = randomBytes(32).toString('hex'), cronKey = randomBytes(32).toString('hex');
const safeEnv = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('PG') && !key.startsWith('VERCEL') && !key.includes('TOKEN') && !key.includes('API_KEY') && !key.includes('SECRET') && !key.includes('DATABASE_URL')));
const ports = new Set();
async function freePort() {
  for (;;) {
    const server = net.createServer();
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const port = server.address().port;
    await new Promise(resolve => server.close(resolve));
    if (!ports.has(port)) { ports.add(port); return port; }
  }
}
function command(program, args, env = safeEnv) {
  const result = spawnSync(program, args, { env, cwd: root, encoding: 'utf8' });
  if (result.status !== 0) throw new Error(`${program} failed: ${(result.stderr || result.error?.message || '').slice(-2000)}`);
  return result.stdout;
}
function child(program, args, env, name) {
  const log = createWriteStream(path.join(scratch, `${name}-${logs.length}.log`));
  logs.push(log);
  const engine = name.startsWith('backend') || name.includes('worker');
  const processHandle = spawn(program, args, { env: hostedMode && engine ? { ...env, ...hostedSettings } : env, cwd: root, stdio: ['ignore', 'pipe', 'pipe'] });
  processHandle.stdout.pipe(log, { end: false }); processHandle.stderr.pipe(log, { end: false });
  children.push(processHandle);
  return processHandle;
}
async function stop(processHandle) {
  if (!processHandle || processHandle.exitCode !== null || processHandle.signalCode !== null) return;
  const exited = new Promise(resolve => processHandle.once('exit', resolve));
  processHandle.kill('SIGTERM');
  await Promise.race([exited, delay(7000)]);
  if (processHandle.exitCode === null && processHandle.signalCode === null) { processHandle.kill('SIGKILL'); await exited; }
}
async function waitFor(test, processHandle, timeout = 40_000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (processHandle?.exitCode !== null && processHandle?.exitCode !== undefined) throw new Error('Owned integration process exited; inspect only its synthetic logs: ' + scratch);
    try { if (await test()) return; } catch { /* Poll the same live process. */ }
    await delay(100);
  }
  throw new Error('Local integration condition timed out: ' + scratch);
}
try {
  const pgPort = await freePort();
  command('initdb', ['-D', data, '-A', 'trust', '--no-instructions']);
  command('pg_ctl', ['-D', data, '-l', path.join(scratch, 'postgres.log'), '-o', `-h '' -k ${sockets} -p ${pgPort}`, '-w', 'start']);
  pgStarted = true;
  pool = new pg.Pool({ host: sockets, port: pgPort, user: userInfo().username, database: 'postgres', max: 12, statement_timeout: 15000 });
  bridge = http.createServer(async (request, response) => {
    const atsId = request.url?.match(/^\/ats\/(\d+)$/)?.[1];
    if (verifyAts && request.method === 'GET' && atsId) {
      atsRequests.push(atsId);
      const status = { 503: 503, 429: 429, 404: 404 }[atsId] || 200;
      const body = atsId === '124' ? {} : { id: Number(atsId), title: 'Synthetic Verification Intern',
        absolute_url: atsId === '131' ? 'https://careers.interniq-fixture.example.com/openings?gh_jid=131' : atsId === '130' ? 'https://careers.example.com/internships/130?gh_jid=130' : `https://job-boards.greenhouse.io/interniq_test_fixture/jobs/${atsId}`,
        company_name: 'Synthetic Employer', content: 'Synthetic fixture, no live vacancy', location: { name: 'Remote' },
        application_deadline: new Date(Date.now() + 10 * 86400_000).toISOString().slice(0, 10), metadata: { sourceRevision } };
      response.writeHead(status, { 'Content-Type': 'application/json' }).end(JSON.stringify(body)); return;
    }
    if (request.method !== 'POST' || request.url !== '/sql') { response.writeHead(404).end(); return; }
    let connection;
    try {
      const identity = new URL(request.headers['neon-connection-string'] || '');
      assert.equal(identity.hostname, 'ep-test.interniq.invalid');
      assert.equal(identity.username, 'synthetic');
      let body = '';
      for await (const chunk of request) { body += chunk; if (body.length > 4_000_000) throw new Error('SQL fixture request exceeds limit'); }
      const payload = JSON.parse(body);
      const arrayMode = request.headers['neon-array-mode'] === 'true';
      const rawText = request.headers['neon-raw-text-output'] === 'true';
      connection = await pool.connect();
      const execute = async query => {
        const result = await connection.query({ text: query.query, values: query.params ?? [],
          ...(arrayMode ? { rowMode: 'array' } : {}), ...(rawText ? { types: { getTypeParser: () => value => value } } : {}) });
        return { command: result.command, rowCount: result.rowCount, rows: result.rows, fields: result.fields.map(field => ({ name: field.name, dataTypeID: field.dataTypeID })) };
      };
      let result;
      if (Array.isArray(payload.queries)) {
        await connection.query('BEGIN');
        try { result = { results: [] }; for (const query of payload.queries) result.results.push(await execute(query)); await connection.query('COMMIT'); }
        catch (error) { await connection.query('ROLLBACK'); throw error; }
      } else result = await execute(payload);
      response.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(result));
    } catch (error) {
      response.writeHead(400, { 'Content-Type': 'application/json' }).end(JSON.stringify({ code: error.code || 'TEST_ERROR', message: error.message }));
    } finally { connection?.release(); }
  });
  await new Promise(resolve => bridge.listen(0, '127.0.0.1', resolve));
  const bridgeUrl = `http://127.0.0.1:${bridge.address().port}`;
  const backendPort = await freePort(), frontendPort = await freePort();
  const frontend = `http://127.0.0.1:${frontendPort}`, backend = `https://127.0.0.1:${backendPort}`;
  const cert = path.join(scratch, 'local-ca.pem'), key = path.join(scratch, 'local-key.pem');
  command('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', key, '-out', cert, '-days', '1', '-subj', '/CN=127.0.0.1', '-addext', 'subjectAltName=IP:127.0.0.1,DNS:localhost']);
  const common = { ...safeEnv, DATABASE_URL: syntheticDsn, INTERNIQ_DATABASE_URL: syntheticDsn,
    INTERNIQ_TEST_SQL_BRIDGE: bridgeUrl, INTERNIQ_TEST_ATS_FIXTURE: verifyAts ? '1' : '0', INTERNIQ_TEST_STRICT_SOURCE_VERIFICATION: verifySourceFreshness ? '1' : '0', INTERNIQ_BACKEND_API_KEY: serviceKey,
    INTERNIQ_BACKEND_URL: backend, INTERNIQ_ENGINE_URL: backend + '/verification', INTERNIQ_ENGINE_SECRET: serviceKey,
    CRON_SECRET: '', INTERNIQ_ALLOWED_ORIGINS: frontend, INTERNIQ_FRONTEND_ORIGIN: '',
    ENV: 'development', LLM_PROVIDER: 'deterministic', INTERNIQ_INLINE_WORKER: '0',
    INTERNIQ_GREENHOUSE_BOARDS: '', INTERNIQ_LEVER_SITES: '', REMOTIVE_ENABLED: '', ADZUNA_APP_ID: '', ADZUNA_APP_KEY: '',
    OMP_NUM_THREADS: '1', SQLITE_DB_PATH: path.join(scratch, 'owned.sqlite3'), INTERNIQ_SOURCE_CACHE_DB: path.join(scratch, 'cache.sqlite3'),
    INTERNIQ_TEST_BACKEND_PORT: String(backendPort), INTERNIQ_TEST_TLS_KEY: key, INTERNIQ_TEST_TLS_CERT: cert,
  };
  for (const name of ['001_workspace.sql', '002_authoritative_tracker.sql', '003_fixed_session_expiry.sql']) {
    for (const statement of migrationStatements(await readFile(path.join(web, 'migrations', name), 'utf8'))) await pool.query(statement);
  }
  const ca = await readFile(cert);
  const healthy = () => new Promise(resolve => {
    const request = https.get(backend + '/api/health', { ca, timeout: 1000 }, response => { response.resume(); resolve(response.statusCode === 200); });
    request.on('error', () => resolve(false)); request.on('timeout', () => request.destroy());
  });
  let api = child(path.join(root, '.venv/bin/python'), ['scripts/integration_backend.py'], common, 'backend');
  await waitFor(healthy, api, 60000);
  const next = child(process.execPath, [path.join(web, 'node_modules/next/dist/bin/next'), 'start', web, '--hostname', '127.0.0.1', '--port', String(frontendPort)], {
    ...common, CRON_SECRET: cronKey, NODE_ENV: 'production', NODE_EXTRA_CA_CERTS: cert,
    NODE_OPTIONS: `--import=${pathToFileURL(path.join(web, 'scripts/integration/local-fetch.mjs')).href}`, NEXT_PUBLIC_API_URL: '',
  }, 'next');
  await waitFor(async () => (await fetch(frontend + '/api/internal/retention')).status === 401, next);
  const opened = await fetch(frontend + '/api/workspace', { method: 'POST', headers: { Origin: frontend } });
  assert.equal(opened.status, 200, await opened.text());
  const cookie = opened.headers.get('set-cookie').split(';')[0];
  const token = cookie.slice(cookie.indexOf('=') + 1);
  const owner = createHash('sha256').update(token).digest('hex');
  checks.push('actual_Next_private_session_persisted_in_local_PostgreSQL');
  if (verifyOps) {
    const health = await fetch(frontend + '/api/health');
    const body = await health.json();
    assert.equal(health.status, 503, JSON.stringify(body));
    assert.equal(body.ready, false); assert.equal(body.backend.worker_alive, false);
    checks.push('frontend_propagates_backend_degradation_before_worker_start');
    const storageChild = spawn(path.join(root, '.venv/bin/python'), ['scripts/verify_query_cache_storage.py'], { env: common, cwd: root, stdio: ['ignore', 'pipe', 'pipe'] });
    children.push(storageChild);
    let storageText = '', storageError = '';
    storageChild.stdout.on('data', data => { storageText += data; });
    storageChild.stderr.on('data', data => { storageError += data; });
    const storageExit = await new Promise(resolve => storageChild.once('exit', resolve));
    assert.equal(storageExit, 0, storageError.slice(-1500));
    const storage = JSON.parse(storageText.trim());
    assert.equal(storage.all_passed, true);
    checks.push(...storage.checks);
  }

  if (verifyAts) {
    const verify = (url, includeCookie = true, origin = frontend) => fetch(frontend + '/api/sources/check', {
      method: 'POST', headers: { Origin: origin, ...(includeCookie ? { Cookie: cookie } : {}), 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }), signal: AbortSignal.timeout(15000) });
    assert.equal((await verify('https://example.com/job', false)).status, 401);
    assert.equal((await verify('https://example.com/job', true, 'https://untrusted.example')).status, 403);
    checks.push('listing_verification_requires_owned_same_origin_session');
    const unknownResponse = await verify('https://example.com/job');
    assert.equal(unknownResponse.status, 200);
    assert.equal((await unknownResponse.json()).status, 'unknown');
    assert.equal(atsRequests.length, 0);
    for (const id of ['123', '124', '503', '429', '404']) {
      const response = await verify(`https://job-boards.greenhouse.io/interniq_test_fixture/jobs/${id}`);
      const result = await response.json(); assert.equal(response.status, 200, JSON.stringify(result));
      assert.equal(result.status, id === '123' ? 'active' : 'unknown', JSON.stringify(result));
      assert.equal(result.employerIdentityVerified, false);
      assert.equal(result.job, undefined);
      assert.equal(atsRequests.filter(item => item === id).length, ['429', '503'].includes(id) ? 2 : 1);
    }
    checks.push('actual_Next_ATS_fixture_matching_record_is_active_without_identity_guarantee');
    checks.push('actual_Next_ATS_fixture_malformed_rate_limited_failed_and_missing_stay_unknown');
    checks.push('actual_Next_ATS_transient_retries_are_bounded_to_two_attempts');
  }

  const docx = path.join(scratch, 'synthetic-resume.docx');
  command(path.join(root, '.venv/bin/python'), ['-c', "from docx import Document; import sys; d=Document(); d.add_heading('Engineering Fixture Student',0); d.add_paragraph('fixture@example.invalid'); d.add_paragraph('B.Tech Computer Science, Synthetic University, Graduation 2027'); d.add_paragraph('CGPA: 8.3/10'); d.add_paragraph('Skills: Python, SQL'); d.save(sys.argv[1])", docx], common);
  const form = new FormData(); form.set('file', new File([await readFile(docx)], 'synthetic-resume.docx')); form.set('hosted_processing_consent', String(hostedMode));
  const uploaded = await fetch(frontend + '/api/profile/upload', { method: 'POST', headers: { Origin: frontend, Cookie: cookie }, body: form });
  let extracted = await uploaded.json();
  assert.equal(uploaded.status, 200, JSON.stringify(extracted));
  assert.equal(extracted.extractionMetadata.backend, hostedMode ? 'hosted_structured_extraction' : 'rules');
  assert.equal(extracted.profileConfirmed, false);
  assert.equal(extracted.institution, 'Synthetic University');
  const pdf = await PDFDocument.create();
  const page = pdf.addPage([595, 842]), font = await pdf.embedFont(StandardFonts.Helvetica);
  for (const [text, x, y] of [
    ['Engineering Fixture Student', 42, 780], ['fixture@example.invalid', 42, 752],
    ['Education', 42, 710], ['Skills: Python, SQL', 330, 710],
    ['B.Tech Computer Science', 42, 682], ['Institution: Synthetic University', 42, 654],
    ['Graduation 2027', 42, 626], ['CGPA: 8.3/10', 42, 598],
  ]) page.drawText(text, { x, y, font, size: 12 });
  const pdfForm = new FormData(); pdfForm.set('file', new File([await pdf.save()], 'synthetic-two-column-resume.pdf'));
  pdfForm.set('hosted_processing_consent', String(hostedMode));
  const pdfResponse = await fetch(frontend + '/api/profile/upload', { method: 'POST', headers: { Origin: frontend, Cookie: cookie }, body: pdfForm });
  extracted = await pdfResponse.json();
  assert.equal(pdfResponse.status, 200, JSON.stringify(extracted));
  assert.equal(extracted.institution, 'Synthetic University');
  assert.equal(extracted.profileConfirmed, false);
  assert.equal(extracted.gpaScale, 10);
  checks.push('actual_two_column_PDF_upload_preserves_evidence_and_requires_confirmation');
  const expiry = await pool.query('SELECT EXTRACT(EPOCH FROM expires_at) AS expiry FROM interniq_workspaces WHERE session_hash=$1', [owner]);
  const stored = await pool.query('SELECT expires_at FROM workspace_lifecycle WHERE workspace_id=$1', [owner.slice(0, 32)]);
  assert.equal(Number(stored.rows[0].expires_at), Math.floor(Number(expiry.rows[0].expiry)));
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM profiles WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 1);
  checks.push('real_DOCX_Next_to_Python_to_PostgreSQL_with_authoritative_deadline');
  const deadline = new Date(Date.now() + 10 * 86400_000).toISOString().slice(0, 10);
  const profile = { ...extracted, name: 'Engineering Fixture Student', email: 'fixture@example.invalid',
    degree: 'B.Tech Computer Science', branch: 'Computer Science', graduationYear: 2027,
    skills: ['Python', 'SQL'], projects: [], gpa: 8.3, gpaScale: 10,
    rolesPreference: ['Python Intern'], locationsPreference: ['Remote'], workModesPreference: ['remote'],
    resumeParsed: true, profileConfirmed: true, factsConfirmed: true, maxPackets: 2 };
  const sources = Array.from({ length: 5 }, (_, index) => ({
    id: `engineering-fixture-${index}`, company: 'Synthetic Engineering Fixture', role: 'Python Intern', location: 'Remote',
    description: `Synthetic test listing ${index}: Build Python and SQL backend APIs.`, requiredSkills: ['Python', 'SQL'],
    eligibleYears: [2027], branches: ['Computer Science'], deadlineDate: deadline,
    minGpa: 7, gpaScale: 10, stipend: 8000, workMode: 'remote', source: 'csv',
    url: `https://example.com/engineering-fixture/${index}`,
  }));
  const snapshot = { profile, sources, packets: {}, trackerItems: [], opportunities: [],
    selectedOpportunity: { id: sources[0].id, company: sources[0].company, role: sources[0].role, location: 'Remote',
      matchScore: 0, eligible: 'UNKNOWN', eligibilityReasons: [], scamSignal: false,
      breakdown: { technical: null, experience: null, location: null }, missingSkills: [], deadline: deadline,
      applyUrl: sources[0].url, portalVerified: false } };
  const savedResponse = await fetch(frontend + '/api/workspace', { method: 'PUT',
    headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' }, body: JSON.stringify({ revision: 0, snapshot }) });
  assert.equal(savedResponse.status, 200, await savedResponse.text());
  const worker = child(path.join(root, '.venv/bin/python'), ['scripts/integration_backend.py', '--worker'], common, 'worker');
  if (verifyOps) {
    await waitFor(async () => {
      const response = await fetch(frontend + '/api/health');
      const body = await response.json();
      return response.status === 200 && body.ready === true && body.backend.worker_alive === true && body.hostedModelAccessVerified === false;
    }, worker);
    checks.push('frontend_observes_idle_worker_heartbeat_without_claiming_hosted_AI_acceptance');
  }

  const runResponse = await fetch(frontend + '/api/agent/run', { method: 'POST',
    headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' }, body: JSON.stringify({ profile, sources }),
    signal: AbortSignal.timeout(120000) });
  const runText = await runResponse.text();
  assert.equal(runResponse.status, 200, runText.slice(-1000));
  const events = runText.split('\n').filter(line => line.startsWith('data:')).map(line => JSON.parse(line.slice(5).trim()));
  assert.equal(events.some(event => event.error), false, JSON.stringify(events.filter(event => event.error)));
  const review = events.findLast(event => event.status === 'awaiting_approval');
  assert.ok(review?.runId && Object.keys(review.packets || {}).length, runText.slice(-1200));
  const opportunityId = Object.keys(review.packets)[0];
  const packet = review.packets[opportunityId];
  if (hostedMode) {
    assert.equal(packet.generationMetadata?.backend, 'model');
    assert.equal(packet.generationMetadata?.provider, 'gemini');
    assert.equal(packet.generationMetadata?.fallback, false);
    checks.push('actual_Gemini_DOCX_PDF_and_worker_draft_without_deterministic_fallback');
  }
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM tracker_events WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 0);
  checks.push('actual_Next_LangGraph_worker_rank_and_packet_pause_without_tracker_write');
  const edit = async text => {
    const response = await fetch(`${frontend}/api/agent/runs/${review.runId}/edit`, { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ opportunityId, tailoredBullets: packet.tailoredBullets, coverLetter: text }) });
    const result = await response.json(); assert.equal(response.status, 200, JSON.stringify(result)); return result;
  };
  const changed = await edit(packet.coverLetter + '\nI won a Nobel Prize in Physics.');
  assert.equal(changed.profileFactsVerified, false);
  const decision = async version => fetch(`${frontend}/api/agent/runs/${review.runId}/resume`, { method: 'POST',
    headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
    body: JSON.stringify({ opportunityId, packetVersion: version, userDecision: 'approve', action: 'save_draft' }), signal: AbortSignal.timeout(90000) });
  const blocked = await decision(changed.version);
  assert.equal(blocked.status, 409, await blocked.text());
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM tracker_events WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 0);
  checks.push('actual_edited_unsupported_claim_blocks_frontend_approval');
  const restored = await edit(packet.coverLetter);
  assert.equal(restored.profileFactsVerified, true);
  const approved = await decision(restored.version);
  const approvalText = await approved.text();
  assert.equal(approved.status, 200, approvalText.slice(-1000));
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM tracker_events WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 1);
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM interniq_tracker_records WHERE session_hash=$1', [owner])).rows[0].count, 1);
  const replayed = await decision(restored.version);
  assert.equal(replayed.status, 409, await replayed.text());
  checks.push('explicit_approval_records_in_both_stores_once_and_replay_is_rejected');
  const extraSource = sources.find(item => !Object.hasOwn(review.packets, item.id));
  assert.ok(extraSource, 'Fixture must include a result outside the initial packet batch');
  const extraResponse = await fetch(frontend + '/api/agent/packet', { method: 'POST',
    headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile, opportunityId: extraSource.id }), signal: AbortSignal.timeout(120000) });
  const extraText = await extraResponse.text();
  assert.equal(extraResponse.status, 200, extraText.slice(-1200));
  const extraEvents = extraText.split('\n').filter(line => line.startsWith('data:')).map(line => JSON.parse(line.slice(5).trim()));
  assert.equal(extraEvents.some(event => event.error), false, JSON.stringify(extraEvents));
  const extraReview = extraEvents.findLast(event => event.status === 'awaiting_approval');
  assert.ok(extraReview?.runId && extraReview.runId !== review.runId, extraText.slice(-1200));
  const extraPacket = extraReview.packets[extraSource.id];
  assert.equal(extraPacket.runId, extraReview.runId);
  const extraJob = await pool.query('SELECT input_json FROM workflow_jobs WHERE run_id=$1', [extraReview.runId]);
  assert.equal(JSON.parse(extraJob.rows[0].input_json).operation, 'prepare_packet');
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM tracker_events WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 1);
  checks.push('additional_selected_packet_uses_its_own_durable_LangGraph_review');
  const extraEdit = await fetch(`${frontend}/api/agent/runs/${extraReview.runId}/edit`, { method: 'POST',
    headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
    body: JSON.stringify({ opportunityId: extraSource.id, tailoredBullets: extraPacket.tailoredBullets,
      coverLetter: extraPacket.coverLetter + '\nI won a Nobel Prize in Physics.' }) });
  const extraChanged = await extraEdit.json();
  assert.equal(extraEdit.status, 200, JSON.stringify(extraChanged));
  assert.equal(extraChanged.profileFactsVerified, false);
  const extraApprove = await fetch(`${frontend}/api/agent/runs/${extraReview.runId}/resume`, { method: 'POST',
    headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
    body: JSON.stringify({ opportunityId: extraSource.id, packetVersion: extraChanged.version,
      userDecision: 'approve', action: 'save_draft' }) });
  assert.equal(extraApprove.status, 409, await extraApprove.text());
  checks.push('additional_packet_unsupported_edit_blocks_durable_approval');
  for (const status of ['Packet Approved', 'Applied']) {
    const bypass = await fetch(frontend + '/api/tracker/record', { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ opportunityId: extraSource.id, status, confirmed: true,
        operationKey: crypto.randomUUID(), packet: extraPacket }) });
    assert.equal(bypass.status, 409, await bypass.text());
  }
  checks.push('production_stateless_tracker_cannot_bypass_graph_approval');
  if (verifySourceFreshness) {
    const freshSource = { ...sources[0], id: 'live-fixture-source', company: 'Synthetic Employer', role: 'Synthetic Verification Intern',
      source: 'greenhouse', sourceRecordId: '123', description: 'Synthetic fixture, no live vacancy',
      url: 'https://job-boards.greenhouse.io/interniq_test_fixture/jobs/123' };
    const currentWorkspace = await (await fetch(frontend + '/api/workspace', { headers: { Cookie: cookie } })).json();
    const saved = await fetch(frontend + '/api/workspace', { method: 'PUT',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ revision: currentWorkspace.revision, snapshot: { ...currentWorkspace.snapshot, sources: [...sources, freshSource] } }) });
    assert.equal(saved.status, 200, await saved.text());
    const prepareFresh = async () => {
      const response = await fetch(frontend + '/api/agent/packet', { method: 'POST',
        headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile, opportunityId: freshSource.id }), signal: AbortSignal.timeout(90000) });
      const text = await response.text(); assert.equal(response.status, 200, text.slice(-1200));
      const events = text.split('\n').filter(line => line.startsWith('data:')).map(line => JSON.parse(line.slice(5).trim()));
      const review = events.findLast(event => event.status === 'awaiting_approval');
      assert.equal(review?.packets?.[freshSource.id]?.sourceVerification?.status, 'matched', text.slice(-1200));
      return review;
    };
    const approveFresh = async review => fetch(`${frontend}/api/agent/runs/${review.runId}/resume`, { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ opportunityId: freshSource.id, packetVersion: review.packets[freshSource.id].version,
        userDecision: 'approve', action: 'save_draft' }), signal: AbortSignal.timeout(90000) });
    const firstReview = await prepareFresh();
    sourceRevision = 'changed-after-review';
    const blocked = await approveFresh(firstReview);
    assert.equal(blocked.status, 409, await blocked.text());
    const status = await (await fetch(`${frontend}/api/agent/runs/${firstReview.runId}`, { headers: { Cookie: cookie } })).json();
    assert.equal(status.completionStatus, 'source_refresh_required');
    assert.equal(status.sourceVerification[freshSource.id].status, 'changed');
    assert.equal((await pool.query('SELECT count(*)::int AS count FROM tracker_events WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 1);
    assert.equal((await pool.query('SELECT count(*)::int AS count FROM interniq_tracker_records WHERE session_hash=$1', [owner])).rows[0].count, 1);
    checks.push('authoritative_worker_refetch_detects_changed_source_and_blocks_both_tracker_stores');
    const secondReview = await prepareFresh();
    assert.notEqual(secondReview.runId, firstReview.runId);
    const approved = await approveFresh(secondReview);
    const result = await approved.json(); assert.equal(approved.status, 200, JSON.stringify(result));
    assert.equal(result.trackerRecord.status, 'Packet Approved');
    assert.equal(result.trackerRecord.packetSnapshot.sourceVerification.status, 'matched');
    assert.equal((await pool.query('SELECT count(*)::int AS count FROM tracker_events WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 2);
    checks.push('fresh_source_baseline_requires_new_review_then_records_explicit_approval');

    // Exercise saved opportunity -> source -> durable Python job, with no entry
    // in snapshot.sources and no request to the arbitrary custom domain.
    const customUrl = 'https://careers.example.com/internships/130?gh_jid=130';
    const customOpportunity = { ...snapshot.selectedOpportunity, id: 'custom-source-fixture',
      company: 'Synthetic Employer', role: 'Synthetic Verification Intern', description: freshSource.description,
      deadlineDate: deadline,
      source: 'greenhouse', sourceTarget: 'interniq_test_fixture', sourceRecordId: '130',
      canonicalUrl: customUrl, applyUrl: customUrl };
    const workspace = await (await fetch(frontend + '/api/workspace', { headers: { Cookie: cookie } })).json();
    const savedCustom = await fetch(frontend + '/api/workspace', { method: 'PUT',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ revision: workspace.revision, snapshot: { ...workspace.snapshot,
        opportunities: [...workspace.snapshot.opportunities, customOpportunity] } }) });
    assert.equal(savedCustom.status, 200, await savedCustom.text());
    const checkedCustom = await fetch(frontend + '/api/sources/check', { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: customUrl, source: 'greenhouse', sourceTarget: 'interniq_test_fixture', sourceRecordId: '130' }) });
    const inspectedCustom = await checkedCustom.json();
    assert.equal(checkedCustom.status, 200, JSON.stringify(inspectedCustom));
    assert.equal(inspectedCustom.status, 'active', JSON.stringify(inspectedCustom));
    assert.equal(inspectedCustom.employerIdentityVerified, false);
    const customResponse = await fetch(frontend + '/api/agent/packet', { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile, opportunityId: customOpportunity.id }), signal: AbortSignal.timeout(90000) });
    const customText = await customResponse.text();
    assert.equal(customResponse.status, 200, customText.slice(-1200));
    const customEvents = customText.split('\n').filter(line => line.startsWith('data:')).map(line => JSON.parse(line.slice(5).trim()));
    const customReview = customEvents.findLast(event => event.status === 'awaiting_approval');
    assert.equal(customReview?.packets?.[customOpportunity.id]?.sourceVerification?.status, 'matched', customText.slice(-1200));
    const customJob = await pool.query('SELECT input_json FROM workflow_jobs WHERE run_id=$1', [customReview.runId]);
    assert.equal(JSON.parse(customJob.rows[0].input_json).listings[0].source_target, 'interniq_test_fixture');
    assert.equal((await pool.query('SELECT count(*)::int AS count FROM tracker_events WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 2);
    checks.push('custom_Greenhouse_URL_retains_board_provenance_through_saved_opportunity_and_durable_packet');

    const corroborated = { ...freshSource, id: 'gh_interniq_test_fixture_131', sourceTarget: 'interniq_test_fixture',
      sourceRecordId: '131', url: 'https://careers.interniq-fixture.example.com/openings?gh_jid=131' };
    const before = await (await fetch(frontend + '/api/workspace', { headers: { Cookie: cookie } })).json();
    const savedEvidence = await fetch(frontend + '/api/workspace', { method: 'PUT',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ revision: before.revision, snapshot: { ...before.snapshot, sources: [...before.snapshot.sources, corroborated] } }) });
    assert.equal(savedEvidence.status, 200, await savedEvidence.text());
    const evidenceResponse = await fetch(frontend + '/api/agent/packet', { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile, opportunityId: corroborated.id }), signal: AbortSignal.timeout(90000) });
    const evidenceText = await evidenceResponse.text();
    assert.equal(evidenceResponse.status, 200, evidenceText.slice(-1200));
    const evidenceEvents = evidenceText.split('\n').filter(line => line.startsWith('data:')).map(line => JSON.parse(line.slice(5).trim()));
    const evidenceReview = evidenceEvents.findLast(event => event.status === 'awaiting_approval');
    const evidencePacket = evidenceReview?.packets?.[corroborated.id];
    assert.equal(evidencePacket?.sourceVerification?.domainBindingVerified, true, evidenceText.slice(-1200));
    assert.equal(evidencePacket.sourceVerification.employerIdentityVerified, false);
    assert.ok(evidencePacket.sourceVerification.domainVerificationEvidence.length);
    const editedEvidence = await fetch(`${frontend}/api/agent/runs/${evidenceReview.runId}/edit`, { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ opportunityId: corroborated.id, tailoredBullets: evidencePacket.tailoredBullets, coverLetter: evidencePacket.coverLetter }) });
    const editedPacket = await editedEvidence.json();
    assert.equal(editedEvidence.status, 200, JSON.stringify(editedPacket));
    assert.deepEqual(editedPacket.sourceVerification, evidencePacket.sourceVerification);
    checks.push('qualified_posting_evidence_survives_Python_mapping_packet_seal_and_edit');
    const approvedEvidence = await fetch(`${frontend}/api/agent/runs/${evidenceReview.runId}/resume`, { method: 'POST',
      headers: { Origin: frontend, Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ opportunityId: corroborated.id, packetVersion: editedPacket.version,
        userDecision: 'approve', action: 'save_draft' }), signal: AbortSignal.timeout(90000) });
    const evidenceResult = await approvedEvidence.json();
    assert.equal(approvedEvidence.status, 200, JSON.stringify(evidenceResult));
    assert.equal(evidenceResult.trackerRecord.packetSnapshot.sourceVerification.domainBindingVerified, true);
    assert.equal(evidenceResult.trackerRecord.packetSnapshot.sourceVerification.employerIdentityVerified, false);
    checks.push('approved_tracker_preserves_corroboration_without_employer_identity_claim');
  }


  await stop(worker);
  if (verifyOps) {
    await waitFor(async () => {
      const response = await fetch(frontend + '/api/health');
      const body = await response.json();
      return response.status === 503 && body.ready === false && body.backend.worker_alive === false;
    }, next);
    checks.push('stopped_worker_degrades_website_readiness');
  }
  // Test-only time advancement; production identity/expiry trigger is restored
  // in this same transaction before any application request resumes.
  await pool.query("BEGIN; ALTER TABLE interniq_workspaces DISABLE TRIGGER interniq_fixed_session_expiry; UPDATE interniq_workspaces SET expires_at=now()-interval '1 minute'; ALTER TABLE interniq_workspaces ENABLE TRIGGER interniq_fixed_session_expiry; COMMIT;");
  await stop(api);
  const failedCleanup = await fetch(frontend + '/api/internal/retention', { headers: { Authorization: 'Bearer ' + cronKey } });
  const failed = await failedCleanup.json(); assert.equal(failedCleanup.status, 503); assert.equal(failed.failed, 1);
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM interniq_workspaces WHERE session_hash=$1', [owner])).rows[0].count, 1);
  checks.push('backend_outage_retains_frontend_retry_target');
  api = child(path.join(root, '.venv/bin/python'), ['scripts/integration_backend.py'], common, 'backend-restarted');
  await waitFor(healthy, api, 60000);
  const cleanup = await fetch(frontend + '/api/internal/retention', { headers: { Authorization: 'Bearer ' + cronKey } });
  const cleaned = await cleanup.json(); assert.equal(cleanup.status, 200, JSON.stringify(cleaned)); assert.equal(cleaned.deleted, 1);
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM profiles WHERE workspace_id=$1', [owner.slice(0, 32)])).rows[0].count, 0);
  assert.equal((await pool.query('SELECT count(*)::int AS count FROM interniq_workspaces WHERE session_hash=$1', [owner])).rows[0].count, 0);
  checks.push('actual_Next_authenticated_cleanup_erases_Python_and_frontend_records');
  assert.equal((await fetch(frontend + '/api/workspace', { headers: { Cookie: cookie } })).status, 401);
  checks.push('expired_browser_identity_cannot_restore_deleted_workspace');
  const receipt = { observed_at: new Date().toISOString(), all_passed: true, checks,
    scope: hostedMode ? 'Actual Gemini calls through local built Next.js, Python HTTPS, durable worker and disposable PostgreSQL; synthetic resumes/listings, test-only Neon bridge; not hosted deployment, live-job or participant acceptance' : 'Actual local built Next.js, Python HTTPS and PostgreSQL; test-only Neon transport bridge; synthetic data and explicit rules extraction; not hosted Neon/LLM acceptance',
    actual_model: hostedMode ? packet.generationMetadata : undefined,
    provider_transport: verifyAts ? 'Exact synthetic ATS path redirected to local HTTP fixtures; not live source evidence' : 'No ATS fixtures enabled',
    scratch_directory: scratch, automatic_application_submission: false };
  const output = path.join(root, 'docs/production-agent/evidence', hostedMode ? 'gemini-combined-local.json' : verifyOps ? 'operations-readiness-local.json' : verifySourceFreshness ? 'source-freshness-local.json' : verifyAts ? 'ats-local-verification.json' : 'combined-local-retention.json');
  await writeFile(output, JSON.stringify(receipt, null, 2) + '\n');
  console.log(JSON.stringify({ all_passed: true, checks: checks.length, receipt: output }));
  if (process.argv.includes('--inspect')) {
    const csv = [['listing_id', 'title', 'company', 'location', 'description', 'required_skills', 'eligible_years', 'eligible_branches', 'min_gpa', 'gpa_scale', 'stipend', 'work_mode', 'deadline', 'url'],
      ...sources.map(source => [source.id, source.role, source.company, source.location, source.description, source.requiredSkills.join(';'), '2027', 'Computer Science', '7', '10', '8000', 'remote', deadline, source.url])]
      .map(row => row.map(value => '"' + String(value).replaceAll('"', '""') + '"').join(',')).join('\n');
    const csvPath = path.join(scratch, 'synthetic-listings.csv');
    await writeFile(csvPath, csv + '\n');
    child(path.join(root, '.venv/bin/python'), ['scripts/integration_backend.py', '--worker'], common, 'inspection-worker');
    console.log(JSON.stringify({ inspection_url: `http://interniq-test-${frontendPort}.localhost:${frontendPort}/app/profile`, fixture_path: docx,
      fixture_csv: csvPath,
      scope: 'Disposable synthetic local browser inspection; stop this script to close its processes' }));
    await new Promise(resolve => { process.once('SIGINT', resolve); process.once('SIGTERM', resolve); });
  }
} finally {
  for (const handle of children.reverse()) await stop(handle);
  if (bridge) await new Promise(resolve => bridge.close(resolve));
  if (pool) await pool.end();
  for (const log of logs) log.end();
  if (pgStarted) command('pg_ctl', ['-D', data, '-m', 'fast', '-w', 'stop']);
}
