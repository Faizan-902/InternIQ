import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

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
