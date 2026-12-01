import assert from 'node:assert/strict';
import { test } from 'node:test';
const origin = process.env.INTERNIQ_TEST_ORIGIN || 'http://127.0.0.1:5280';
function request(method, cookie, payload, extra = {}) {
  return fetch(`${origin}/api/workspace`, { method, headers: {
    origin, ...(cookie ? { cookie } : {}),
    ...(payload !== undefined ? { 'content-type': 'application/json' } : {}), ...extra,
  }, ...(payload !== undefined ? { body: JSON.stringify(payload) } : {}) });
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

test('Neon session isolation, save/reload, optimistic concurrency and deletion', async () => {
  const first = await open();
  const second = await open();
  try {
    const profile = await (await fetch(`${origin}/api/profile/sample`, { method: 'POST' })).json();
    const opportunities = await (await fetch(`${origin}/api/opportunities`)).json();
    const packet = { opportunityId: opportunities[0].id, tailoredBullets: [], coverLetter: 'Unverified draft', profileFactsVerified: true, approved: true };
    const timestamp = new Date().toISOString();
    const snapshot = { profile, sources: [], packets: { [packet.opportunityId]: packet }, opportunities,
      selectedOpportunity: opportunities[0], trackerItems: [{
        id: 'storage-test', opportunityId: opportunities[0].id, company: 'Storage test', role: 'Intern',
        status: 'Applied', timestamp, confirmedAt: timestamp, deadline: '',
        packetSnapshot: { ...packet, approved: true },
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
    // A delayed save cannot recreate a workspace after deletion.
    assert.equal((await request('PUT', first, { revision: 1, snapshot })).status, 409);
    assert.equal((await (await request('GET', second)).json()).snapshot, null);
  } finally {
    await request('DELETE', first);
    await request('DELETE', second);
  }
});
