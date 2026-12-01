import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  buildWorkspaceExport,
  exportDeadlineIcs,
  exportPacketJson,
  exportPacketMarkdown,
} from '../src/lib/reminders.ts';

test('workspace PUT strips client-forged approved=true and overrides trackerItems from authoritative table', () => {
  const workspaceRoute = fs.readFileSync(
    path.join(process.cwd(), 'src/app/api/workspace/route.ts'),
    'utf8',
  );
  assert.match(workspaceRoute, /packet\.approved\s*=\s*false/);
  assert.match(workspaceRoute, /payload\.snapshot\.trackerItems\s*=\s*await\s+trackerRecords\(id\)/);
  assert.match(workspaceRoute, /!validPacketSeal\(id,/);
});

test('authoritative tracker record endpoint validates ownership, confirmation literal, idempotency key, and server seal', () => {
  const recordRoute = fs.readFileSync(
    path.join(process.cwd(), 'src/app/api/tracker/record/route.ts'),
    'utf8',
  );
  assert.match(recordRoute, /confirmed:\s*z\.literal\(true\)/);
  assert.match(recordRoute, /operationKey:\s*z\.string\(\)\.uuid\(\)/);
  assert.match(recordRoute, /await\s+ownedWorkspace\(\)/);
  assert.match(recordRoute, /interniq_tracker_operations/);
  assert.match(recordRoute, /interniq_tracker_records/);
});

test('generates ICS deadline reminders, packet exports, and workspace export with backup limits', () => {
  const ics = exportDeadlineIcs([
    {
      id: 'opp-1',
      company: 'Acme, Labs',
      role: 'Backend Intern',
      deadlineDate: '2026-12-15',
      applyUrl: 'https://example.com/jobs/1',
    },
    {
      id: 'opp-no-date',
      company: 'NoDate',
      role: 'Intern',
      deadlineDate: null,
    },
  ]);
  assert.ok(ics);
  assert.match(ics, /BEGIN:VCALENDAR/);
  assert.match(ics, /DTSTART;VALUE=DATE:20261215/);
  assert.match(ics, /TRIGGER:-P3D/);
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, 1);
  assert.equal(exportDeadlineIcs([{ id: 'x', company: 'C', role: 'R', deadlineDate: null }]), null);

  const profile = {
    name: 'Sadiqua',
    email: 'sadiqua@example.edu',
    degree: 'B.Tech',
    branch: 'CS',
    graduationYear: 2026,
    skills: ['Python', 'SQL'],
    rolesPreference: ['Backend Intern'],
    locationsPreference: ['Remote'],
    resumeParsed: true,
  };
  const packet = {
    opportunityId: 'opp-1',
    tailoredBullets: ['Built Python pipelines.'],
    coverLetter: 'Dear Hiring Team,',
    profileFactsVerified: true,
    approved: true,
  };
  const opp = {
    id: 'opp-1',
    company: 'Acme',
    role: 'Backend Intern',
    location: 'Remote',
    matchScore: 90,
    eligible: 'ELIGIBLE',
    eligibilityReasons: [],
    scamSignal: false,
    breakdown: { technical: 90, experience: 80, location: 100 },
    missingSkills: [],
    deadline: '14 days left',
    deadlineDate: '2026-12-15',
    applyUrl: 'https://example.com/jobs/1',
    portalVerified: false,
  };

  const md = exportPacketMarkdown(profile, packet, opp);
  assert.match(md, /# Application Packet: Backend Intern at Acme/);
  const jsonText = exportPacketJson(profile, packet, opp);
  assert.equal(JSON.parse(jsonText).applicant.name, 'Sadiqua');

  const workspaceExport = buildWorkspaceExport({
    profile,
    sources: [],
    packets: { 'opp-1': packet },
    trackerItems: [{
      id: 't-1',
      opportunityId: 'opp-1',
      company: 'Acme',
      role: 'Backend Intern',
      status: 'Applied',
      timestamp: '2026-12-01T12:00:00.000Z',
      deadline: '14 days left',
      deadlineDate: '2026-12-15',
    }],
    opportunities: [opp],
    selectedOpportunity: opp,
  });
  assert.equal(workspaceExport.deadlineReminders.length, 1);
  assert.match(workspaceExport.exportNotice, /provider retention policies/);
});

test('workflow review, workspace reload/delete, and tracker route synchronize Neon and Python state safely', () => {
  const reviewSrc = fs.readFileSync(
    path.join(process.cwd(), 'src/server/workflow/review.ts'),
    'utf8',
  );
  assert.match(reviewSrc, /persistTrackerRecordToNeon/);
  assert.match(reviewSrc, /trackerRecord/);

  const workspaceSrc = fs.readFileSync(
    path.join(process.cwd(), 'src/app/api/workspace/route.ts'),
    'utf8',
  );
  assert.match(workspaceSrc, /syncPythonTrackerRecords/);
  assert.match(workspaceSrc, /if\s*\(\s*!cleanup\.ok\s*\)/);

  const clientSrc = fs.readFileSync(
    path.join(process.cwd(), 'src/server/workflow/client.ts'),
    'utf8',
  );
  assert.match(clientSrc, /if\s*\(\s*!owner\?\.\s*snapshot\s*\)\s*throw\s+new\s+RequestInputError/);
  assert.doesNotMatch(clientSrc, /anonymous/);

  const editorSrc = fs.readFileSync(
    path.join(process.cwd(), 'src/features/packets/PacketEditor.tsx'),
    'utf8',
  );
  const workingIdx = editorSrc.indexOf('setWorking(false);');
  const updateIdx = editorSrc.indexOf('updatePacket(packet);');
  assert.ok(workingIdx > -1 && updateIdx > -1 && workingIdx < updateIdx);

  const recordRouteSrc = fs.readFileSync(
    path.join(process.cwd(), 'src/app/api/tracker/record/route.ts'),
    'utf8',
  );
  assert.match(recordRouteSrc, /forwardTrackerRecordToPython/);

  const persistenceSrc = fs.readFileSync(
    path.join(process.cwd(), 'src/server/trackerPersistence.ts'),
    'utf8',
  );
  assert.match(persistenceSrc, /seenOppIds/);
  assert.match(persistenceSrc, /normalizeIsoTimestamp/);
  assert.match(persistenceSrc, /STATUS_STAGE/);

  const streamSrc = fs.readFileSync(
    path.join(process.cwd(), 'src/server/workflow/stream.ts'),
    'utf8',
  );
  assert.match(streamSrc, /sealPacket/);
});
