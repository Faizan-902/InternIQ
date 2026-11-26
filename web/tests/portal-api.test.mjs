import assert from 'node:assert/strict';
import { test } from 'node:test';

const origin = process.env.INTERNIQ_TEST_ORIGIN || 'http://127.0.0.1:5174';
const request = (path, payload) => fetch(`${origin}/api/${path}`, {
  method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload),
});

test('sample résumé, import, streamed discovery, grounded draft and approval audit', async () => {
  const sample = await request('profile/sample', {});
  assert.equal(sample.status, 200);
  const profile = await sample.json();
  assert.equal(profile.graduationYear, 2027);
  assert.ok(profile.skills.includes('Python'));

  const response = await request('sources/ingest', {
    csv_text: 'title,company,url,required_skills,deadline\nPlatform Intern,Example Systems,https://example.com/jobs/1,Python,2090-12-20',
  });
  assert.equal(response.status, 200);
  const { sources } = await response.json();
  assert.equal(sources.length, 1);

  const stream = await request('agent/run', { profile, sources });
  assert.match(stream.headers.get('content-type'), /event-stream/);
  const events = (await stream.text()).trim().split('\n\n').map((line) => JSON.parse(line.slice(6)));
  assert.equal(events.length, 9);
  assert.equal(events.at(-1).step, '09 RECORD');
  const { opportunities } = events.at(-1);
  assert.equal(opportunities.length, 15);
  assert.equal(opportunities.filter((item) => item.scamSignal).length, 2);
  assert.equal(opportunities.find((item) => item.id === sources[0].id).eligible, 'ELIGIBLE');

  const opportunityId = 'catalog-google';
  const packetResponse = await request('drafts/generate', { profile, opportunityId });
  assert.equal(packetResponse.status, 200);
  const packet = await packetResponse.json();
  assert.ok(packet.profileFactsVerified);
  assert.ok(packet.tailoredBullets.length);
  const edited = await request('drafts/verify', {
    profile, opportunityId, coverLetter: packet.coverLetter, tailoredBullets: ['I fabricated a project metric.'],
  });
  assert.equal((await edited.json()).profileFactsVerified, false);
});
