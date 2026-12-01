import assert from 'node:assert/strict';
import { test } from 'node:test';
const origin = process.env.INTERNIQ_TEST_ORIGIN || 'http://127.0.0.1:5280';
const request = (path, payload, cookie, method = 'POST') => fetch(`${origin}/api/${path}`, {
  method, headers: { origin, 'content-type': 'application/json', ...(cookie ? { cookie } : {}) },
  ...(payload !== undefined ? { body: JSON.stringify(payload) } : {}),
});
async function session() {
  const response = await request('workspace');
  assert.equal(response.status, 200);
  return response.headers.get('set-cookie').split(';')[0];
}
async function save(cookie, snapshot, revision) {
  const response = await request('workspace', { snapshot, revision }, cookie, 'PUT');
  assert.equal(response.status, 200, await response.clone().text());
  return (await response.json()).revision;
}

test('web uses Python ranker and verifier; authoritative approvals, isolation, rejection and deletion', async () => {
  const cookie = await session();
  const other = await session();
  try {
    const profile = await (await request('profile/sample', {})).json();
    profile.factsConfirmed = true; profile.profileConfirmed = true;
    const ingest = await request('sources/ingest', {
      csv_text: 'title,company,url,required_skills,deadline,eligible_years\nPlatform Intern,Example,https://example.com/jobs/1,Python,2090-12-20,2027',
    });
    const { sources } = await ingest.json();
    const initial = await (await request('opportunities', undefined, cookie, 'GET')).json();
    let revision = await save(cookie, { profile, sources, opportunities: initial, selectedOpportunity: initial[0], packets: {}, trackerItems: [] }, 0);
    assert.equal((await request('agent/run', { profile, sources })).status, 401);
    assert.equal((await request('agent/run', { profile: { ...profile, name: 'Changed without saving' }, sources }, cookie)).status, 409);
    const stream = await request('agent/run', { profile, sources }, cookie);
    const events = (await stream.text()).trim().split('\n\n').map(line => JSON.parse(line.slice(6)));
    assert.equal(events.length, 9, JSON.stringify(events));
    const opportunities = events.at(-1).opportunities;
    const selectedOpportunity = opportunities.find(item => item.id === sources[0].id);
    assert.equal(selectedOpportunity.eligible, 'ELIGIBLE');
    assert.equal(selectedOpportunity.source, 'csv');
    assert.ok(selectedOpportunity.sourceRecordId);
    assert.equal(selectedOpportunity.canonicalUrl, 'https://example.com/jobs/1');
    assert.equal(selectedOpportunity.applyUrl, 'https://example.com/jobs/1');
    assert.ok(selectedOpportunity.retrievedAt);
    assert.equal(selectedOpportunity.sourceChecked, true);
    assert.equal(selectedOpportunity.employerLegitimacyGuaranteed, false);
    assert.match(selectedOpportunity.weightsVersion, /ranker_v2/);
    assert.deepEqual(Object.keys(selectedOpportunity.factorScores).sort(), ['deadline', 'preference_fit', 'semantic_fit', 'skills']);
    assert.equal(selectedOpportunity.semanticBackend, 'TF-IDF fallback');
    assert.ok(opportunities.some(item => item.unknownSkills?.length));
    const snapshot = { profile, sources, opportunities, selectedOpportunity, packets: {}, trackerItems: [] };
    revision = await save(cookie, snapshot, revision);
    const packetResponse = await request('drafts/generate', { profile, opportunityId: selectedOpportunity.id }, cookie);
    assert.equal(packetResponse.status, 200, await packetResponse.clone().text());
    const packet = await packetResponse.json();
    assert.equal(packet.profileFactsVerified, true);
    assert.ok(packet.verificationToken);
    assert.equal(packet.generationMetadata.backend, 'deterministic');
    snapshot.packets = { [packet.opportunityId]: { ...packet, version: 1 } };
    revision = await save(cookie, snapshot, revision);
    const sealed = (await (await request('workspace', undefined, cookie, 'GET')).json()).snapshot.packets[packet.opportunityId];
    assert.equal(sealed.profileFactsVerified, true);
    const edited = await request('drafts/verify', { profile, opportunityId: selectedOpportunity.id,
      tailoredBullets: ['I won an award and increased revenue by 90%.'], coverLetter: packet.coverLetter }, cookie);
    assert.equal((await edited.json()).profileFactsVerified, false);
    const bad = await request('tracker/record', { opportunityId: selectedOpportunity.id, status: 'Applied', confirmed: true,
      operationKey: crypto.randomUUID(), packet: { tailoredBullets: ['I fabricated an award.'], coverLetter: packet.coverLetter } }, cookie);
    assert.equal(bad.status, 409, await bad.clone().text());
    assert.deepEqual((await (await request('workspace', undefined, cookie, 'GET')).json()).snapshot.trackerItems, []);
    // Forged client flags and tracker snapshots do not become authoritative records.
    snapshot.packets = { [packet.opportunityId]: { ...packet, coverLetter: 'I fabricated an award.', profileFactsVerified: true, approved: true } };
    snapshot.trackerItems = [{ id: 'forged', opportunityId: packet.opportunityId, company: 'Example', role: 'Intern', status: 'Applied', timestamp: new Date().toISOString(), confirmedAt: new Date().toISOString(), deadline: '' }];
    revision = await save(cookie, snapshot, revision);
    const restored = (await (await request('workspace', undefined, cookie, 'GET')).json()).snapshot;
    assert.equal(restored.packets[packet.opportunityId].profileFactsVerified, false);
    assert.equal(restored.packets[packet.opportunityId].approved, false);
    assert.deepEqual(restored.trackerItems, []);
    const operation = { opportunityId: packet.opportunityId, status: 'Applied', confirmed: true, operationKey: crypto.randomUUID(), packet };
    const approval = await request('tracker/record', operation, cookie);
    assert.equal(approval.status, 200, await approval.clone().text());
    assert.equal((await approval.json()).status, 'Applied');
    assert.equal((await request('tracker/record', operation, cookie)).status, 200);
    const conflicting = await request('tracker/record', { ...operation, status: 'Packet Approved' }, cookie);
    assert.equal(conflicting.status, 409);
    const parallel = { ...operation, operationKey: crypto.randomUUID() };
    const duplicates = await Promise.all([request('tracker/record', parallel, cookie), request('tracker/record', parallel, cookie)]);
    assert.deepEqual(duplicates.map(response => response.status), [200, 200]);
    const after = (await (await request('workspace', undefined, cookie, 'GET')).json()).snapshot;
    assert.equal(after.trackerItems.length, 1);
    assert.ok(after.trackerItems[0].appliedConfirmedAt);
    assert.equal((await request('tracker/record', operation, other)).status >= 400, true);
    // Recheck the deadline at recording time using the server's stored source.
    snapshot.sources[0].deadlineDate = '2020-01-01';
    await save(cookie, snapshot, revision);
    const expired = await request('tracker/record', { ...operation, operationKey: crypto.randomUUID() }, cookie);
    assert.equal(expired.status, 409);
    assert.equal((await request('tracker/record', operation, cookie, 'POST')).status, 200); // same operation is idempotent
    assert.equal((await request('tracker/record', { opportunityId: packet.opportunityId, confirmed: true }, cookie, 'DELETE')).status, 200);
    assert.deepEqual((await (await request('workspace', undefined, cookie, 'GET')).json()).snapshot.trackerItems, []);
    assert.equal((await request('tracker/record', operation, cookie)).status, 409);
  } finally {
    await request('workspace', undefined, cookie, 'DELETE');
    await request('workspace', undefined, other, 'DELETE');
  }
});
