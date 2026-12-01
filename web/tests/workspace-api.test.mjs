import assert from 'node:assert/strict';
import { test } from 'node:test';
const origin = process.env.INTERNIQ_TEST_ORIGIN || 'http://127.0.0.1:5280';
function request(method, cookie, payload, extra = {}) {
  return fetch(`${origin}/api/workspace`, { method, headers: {
    origin, ...(cookie ? { cookie } : {}),
    ...(payload !== undefined ? { 'content-type': 'application/json' } : {}), ...extra,
  }, ...(payload !== undefined ? { body: JSON.stringify(payload) } : {}) });
}
function authedPost(path, cookie, payload, extra = {}) {
  return fetch(`${origin}/api/${path}`, { method: 'POST', headers: {
    origin, cookie, 'content-type': 'application/json', ...extra,
  }, body: JSON.stringify(payload) });
}
async function open() {
  const response = await request('POST');
  assert.equal(response.status, 200);
  assert.match(response.headers.get('cache-control'), /no-store/);
  const setCookie = response.headers.get('set-cookie');
  assert.match(setCookie, /HttpOnly/i);
  assert.match(setCookie, /SameSite=Strict/i);
  return setCookie.split(';')[0];
}

test('Neon session isolation, authoritative approvals, transactional events, optimistic concurrency and deletion', async () => {
  const first = await open();
  const second = await open();
  try {
    const profile = await (await fetch(`${origin}/api/profile/sample`, { method: 'POST' })).json();
    const opportunities = await (await fetch(`${origin}/api/opportunities`)).json();
    const packet = { opportunityId: opportunities[0].id, tailoredBullets: [], coverLetter: 'Unverified draft', profileFactsVerified: true, approved: true };
    const timestamp = new Date().toISOString();

    // 1. A browser cannot establish approval or Applied status merely by uploading a snapshot containing approved: true
    const forgedSnapshot = {
      profile, sources: [], packets: { [packet.opportunityId]: { ...packet, approved: true } }, opportunities,
      selectedOpportunity: opportunities[0], trackerItems: [{
        id: 'storage-test', opportunityId: opportunities[0].id, company: 'Storage test', role: 'Intern',
        status: 'Applied', timestamp, confirmedAt: timestamp, deadline: '',
        packetSnapshot: { ...packet, approved: true },
      }],
    };
    assert.equal((await request('PUT', first, { revision: 0, snapshot: forgedSnapshot })).status, 403);

    // 2. Establish authoritative server approval & transactional tracker event
    const approvedRes = await authedPost('packets/approve', first, {
      opportunityId: packet.opportunityId,
      profile,
      tailoredBullets: packet.tailoredBullets,
      coverLetter: packet.coverLetter,
      confirmed: true,
    });
    assert.equal(approvedRes.status, 200);
    const approvedPacket = await approvedRes.json();
    assert.equal(approvedPacket.approved, true);

    const idempotencyKey = `apply-${packet.opportunityId}`;
    const eventRes = await authedPost('tracker/events', first, {
      opportunityId: packet.opportunityId,
      company: 'Storage test',
      role: 'Intern',
      status: 'Applied',
      confirmed: true,
      idempotencyKey,
    });
    assert.equal(eventRes.status, 200);
    const eventBody = await eventRes.json();

    // Replaying identical idempotency key returns same event; conflicting reuse returns 409
    const replayRes = await authedPost('tracker/events', first, {
      opportunityId: packet.opportunityId,
      company: 'Storage test',
      role: 'Intern',
      status: 'Applied',
      confirmed: true,
      idempotencyKey,
    });
    assert.equal(replayRes.status, 200);
    assert.equal((await replayRes.json()).eventId, eventBody.eventId);

    const conflictRes = await authedPost('tracker/events', first, {
      opportunityId: packet.opportunityId,
      company: 'Storage test',
      role: 'Intern',
      status: 'Interview',
      confirmed: true,
      idempotencyKey,
    });
    assert.equal(conflictRes.status, 409);

    // 3. Now snapshot persistence succeeds for the authorized workspace
    const snapshot = {
      profile, sources: [], packets: { [packet.opportunityId]: approvedPacket }, opportunities,
      selectedOpportunity: opportunities[0], trackerItems: [{
        id: eventBody.eventId, opportunityId: opportunities[0].id, company: 'Storage test', role: 'Intern',
        status: 'Applied', timestamp: eventBody.confirmedAt, confirmedAt: eventBody.confirmedAt, deadline: '',
        packetSnapshot: approvedPacket,
      }],
    };
    const saved = await request('PUT', first, { revision: 0, snapshot });
    assert.equal(saved.status, 200, await saved.clone().text());
    assert.equal((await saved.json()).revision, 1);
    const restored = await (await request('GET', first)).json();
    assert.deepEqual(restored.snapshot.profile, snapshot.profile);
    assert.deepEqual(restored.snapshot.trackerItems, []);
    assert.equal(restored.snapshot.packets[packet.opportunityId].profileFactsVerified, false);
    assert.equal(restored.revision, 1);
    assert.equal((await (await request('GET', second)).json()).snapshot, null);
    assert.equal((await request('GET')).status, 401);
    assert.equal((await request('PUT', first, { revision: 0, snapshot })).status, 409);
    assert.equal((await request('PUT', first, { revision: 1, snapshot }, { origin: 'https://attacker.invalid' })).status, 403);
    assert.equal((await request('DELETE', first, undefined, { origin: 'https://attacker.invalid' })).status, 403);
    assert.equal((await request('POST', undefined, undefined, { origin: 'https://attacker.invalid' })).status, 403);
    const invalid = structuredClone(snapshot);
    delete invalid.trackerItems[0].confirmedAt;
    assert.equal((await request('PUT', first, { revision: 1, snapshot: invalid })).status, 422);
    assert.equal((await request('PUT', first, { revision: 1, snapshot: { unbounded: 'x'.repeat(1_000_001) } })).status, 422);
    assert.equal((await request('DELETE', first)).status, 200);
    assert.equal((await request('GET', first)).status, 401);
    assert.equal((await request('PUT', first, { revision: 1, snapshot })).status, 409);
    assert.equal((await (await request('GET', second)).json()).snapshot, null);
  } finally {
    await request('DELETE', first);
    await request('DELETE', second);
  }
});
