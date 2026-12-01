import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';

const origin = process.env.INTERNIQ_TEST_ORIGIN || 'http://127.0.0.1:5174';
const pythonOrigin = process.env.INTERNIQ_BACKEND_URL || '';
const serviceKey = process.env.INTERNIQ_BACKEND_API_KEY || '';
let cookie = '';
let revision = 0;
let snapshot;

async function postJson(path, payload) {
  return fetch(`${origin}/api/${path}`, {
    method: 'POST',
    headers: { origin, cookie, 'content-type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

test('Next.js <-> Python LangGraph real graph execution, edit re-verify, reject, and approve resume', { skip: !pythonOrigin }, async () => {
  const workspace = await fetch(`${origin}/api/workspace`, { method: 'POST', headers: { origin } });
  assert.equal(workspace.status, 200);
  cookie = workspace.headers.get('set-cookie').split(';')[0];
  const token = cookie.split('=')[1];
  const workspaceId = createHash('sha256').update(token).digest('hex').slice(0, 32);

  // Unauthenticated agent/run must require an owned workspace (no anonymous fallback)
  const unauthRun = await fetch(`${origin}/api/agent/run`, {
    method: 'POST',
    headers: { origin, 'content-type': 'application/json' },
    body: JSON.stringify({
      profile: {
        name: 'Test',
        email: 't@example.edu',
        degree: 'B.Tech',
        graduationYear: 2026,
        skills: ['Python'],
        rolesPreference: ['Intern'],
        locationsPreference: ['Remote'],
        resumeParsed: true,
        profileConfirmed: true,
      },
      sources: [],
    }),
  });
  assert.equal(unauthRun.status, 401);
  // 1. Combined health check reaches Python backend
  const health = await fetch(`${origin}/api/health`);
  assert.equal(health.status, 200);
  const healthJson = await health.json();
  assert.equal(healthJson.status, 'healthy');
  assert.equal(healthJson.engine, 'InternIQ Python LangGraph');
  assert.equal(healthJson.backend.checkpointer, 'sqlite_durable');

  // 2. Prepare confirmed profile & imported listing source
  const sampleRes = await postJson('profile/sample', {});
  assert.equal(sampleRes.status, 200);
  const sampleProfile = await sampleRes.json();
  assert.equal(sampleProfile.profileConfirmed, false);

  const confirmedProfile = {
    ...sampleProfile,
    profileConfirmed: true,
    maxPackets: 4,
    workModesPreference: ['remote', 'hybrid'],
  };

  const ingestRes = await postJson('sources/ingest', {
    csv_text:
      'title,company,url,required_skills,deadline,location\n' +
      'Platform Intern,Example Systems,https://example.com/jobs/1,Python,2090-12-20,Remote\n',
  });
  assert.equal(ingestRes.status, 200);
  const { sources } = await ingestRes.json();
  const csvSourceId = sources[0].id;

  const initial = await (await fetch(`${origin}/api/opportunities`)).json();
  snapshot = { profile: confirmedProfile, sources, opportunities: initial, selectedOpportunity: initial[0], packets: {}, trackerItems: [] };
  const save = async () => {
    const response = await fetch(`${origin}/api/workspace`, {
      method: 'PUT',
      headers: { origin, cookie, 'content-type': 'application/json' },
      body: JSON.stringify({ revision, snapshot }),
    });
    assert.equal(response.status, 200, await response.clone().text());
    revision = (await response.json()).revision;
  };
  await save();

  // 3. Stream real LangGraph discovery run through Next.js -> Python
  const runRes = await postJson('agent/run', { profile: confirmedProfile, sources });
  assert.equal(runRes.status, 200);
  const events = (await runRes.text())
    .trim()
    .split('\n\n')
    .filter((l) => l.startsWith('data: '))
    .map((l) => JSON.parse(l.slice(6)));

  const nodes = events.map((ev) => ev.node);
  assert.ok(nodes.includes('perceive'));
  assert.ok(nodes.includes('plan'));
  assert.ok(nodes.includes('act'));
  assert.ok(nodes.includes('observe'));
  assert.ok(nodes.includes('vet'));
  assert.ok(nodes.includes('rank'));
  assert.ok(nodes.includes('generate'));
  assert.equal(nodes.at(-1), 'approval_required');

  const finalEvent = events.at(-1);
  const runId = finalEvent.runId;
  assert.ok(runId);
  assert.equal(finalEvent.opportunities.find((o) => o.id === csvSourceId)?.eligible, 'ELIGIBLE');
  const packetIds = Object.keys(finalEvent.packets);
  assert.equal(packetIds.length, 4);
  const targetOppId = packetIds[0];
  assert.equal(finalEvent.packets[targetOppId].version, 1);

  // 4. Edit packet on paused run with unsupported claim -> fails verification & bumps version to 2
  const editBad = await postJson(`agent/runs/${runId}/edit`, {
    opportunityId: targetOppId,
    tailoredBullets: ['I won a Nobel Prize in Quantum Pizza.'],
    coverLetter: finalEvent.packets[targetOppId].coverLetter,
    profile: confirmedProfile,
  });
  assert.equal(editBad.status, 200);
  const editBadJson = await editBad.json();
  assert.equal(editBadJson.version, 2);
  assert.equal(editBadJson.profileFactsVerified, false);

  // 5. Stale packetVersion (1 instead of 2) is rejected cleanly (409)
  const staleApprove = await postJson(`agent/runs/${runId}/resume`, {
    opportunityId: targetOppId,
    userDecision: 'approve',
    action: 'save_draft',
    packetVersion: 1,
    profile: confirmedProfile,
  });
  assert.equal(staleApprove.status, 409);

  // 6. Reject decision resumes paused run -> review_closed -> zero Python tracker writes
  const rejectRes = await postJson(`agent/runs/${runId}/resume`, {
    opportunityId: targetOppId,
    userDecision: 'reject',
    action: 'save_draft',
    packetVersion: 2,
    profile: confirmedProfile,
  });
  assert.equal(rejectRes.status, 200);
  const rejectJson = await rejectRes.json();
  assert.equal(rejectJson.status, 'review_closed');
  assert.equal(rejectJson.recordedEventId, null);

  const trackerAfterReject = await fetch(`${pythonOrigin}/api/tracker/events`, {
    headers: {
      'X-InternIQ-Workspace': workspaceId,
      ...(serviceKey ? { 'X-InternIQ-Service-Key': serviceKey } : {}),
    },
  });
  assert.equal((await trackerAfterReject.json()).length, 0);

  const neonAfterReject = await (await fetch(`${origin}/api/workspace`, { headers: { cookie } })).json();
  assert.equal(neonAfterReject.snapshot.trackerItems.length, 0);

  // 7. Run a second execution and approve -> records tracker event in Python AND syncs to Neon server-side
  const run2 = await postJson('agent/run', { profile: confirmedProfile, sources });
  const events2 = (await run2.text())
    .trim()
    .split('\n\n')
    .filter((l) => l.startsWith('data: '))
    .map((l) => JSON.parse(l.slice(6)));
  const final2 = events2.at(-1);
  const runId2 = final2.runId;
  const oppId2 = Object.keys(final2.packets)[0];

  const approveRes = await postJson(`agent/runs/${runId2}/resume`, {
    opportunityId: oppId2,
    userDecision: 'approve',
    action: 'update_tracker',
    packetVersion: 1,
    profile: confirmedProfile,
  });
  assert.equal(approveRes.status, 200);
  const approveJson = await approveRes.json();
  assert.equal(approveJson.status, 'recorded');
  assert.ok(approveJson.recordedEventId);
  assert.equal(approveJson.trackerRecord?.status, 'Applied');

  const trackerAfterApprove = await fetch(`${pythonOrigin}/api/tracker/events`, {
    headers: {
      'X-InternIQ-Workspace': workspaceId,
      ...(serviceKey ? { 'X-InternIQ-Service-Key': serviceKey } : {}),
    },
  });
  assert.equal((await trackerAfterApprove.json()).length, 1);

  // Reloading GET /api/workspace returns the server-persisted Neon tracker item without separate browser writes
  const reloadedWorkspace = await (await fetch(`${origin}/api/workspace`, { headers: { cookie } })).json();
  assert.equal(reloadedWorkspace.snapshot.trackerItems.length, 1);
  assert.equal(reloadedWorkspace.snapshot.trackerItems[0].opportunityId, oppId2);
  assert.equal(reloadedWorkspace.snapshot.trackerItems[0].status, 'Applied');

  // Separate workspace must remain isolated
  const otherWorkspaceTracker = await fetch(`${pythonOrigin}/api/tracker/events`, {
    headers: {
      'X-InternIQ-Workspace': 'other-student-ws',
      ...(serviceKey ? { 'X-InternIQ-Service-Key': serviceKey } : {}),
    },
  });
  assert.equal((await otherWorkspaceTracker.json()).length, 0);

  // 8. Verify real LangGraph observe -> replan loop when roles do not immediately match
  const narrowProfile = {
    ...confirmedProfile,
    rolesPreference: ['Quantum Compiler Architect'],
  };
  snapshot.profile = narrowProfile;
  await save();
  const replanRun = await postJson('agent/run', { profile: narrowProfile, sources });
  assert.equal(replanRun.status, 200);
  const replanEvents = (await replanRun.text())
    .trim()
    .split('\n\n')
    .filter((l) => l.startsWith('data: '))
    .map((l) => JSON.parse(l.slice(6)));
  const planEvents = replanEvents.filter((ev) => ev.node === 'plan');
  const observeEvents = replanEvents.filter((ev) => ev.node === 'observe');
  assert.ok(planEvents.length > 1, `Expected multiple plan iterations during replanning, got ${planEvents.length}`);
  assert.ok(observeEvents.length > 1, `Expected multiple observe evaluations during replanning, got ${observeEvents.length}`);
  const removed = await fetch(`${origin}/api/workspace`, { method: 'DELETE', headers: { origin, cookie } });
  assert.equal(removed.status, 200);
});
