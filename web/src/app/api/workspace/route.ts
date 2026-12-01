import { validPacketSeal } from '../../../server/packetSeal';
import { mergeListings } from '../../../server/portal';
import { trackerRecords } from '../../../server/records';
import { syncPythonTrackerRecords } from '../../../server/trackerPersistence';
import { cookies } from 'next/headers';
import { getPythonBackendUrl, workspaceServiceHeaders } from '../../../server/workflow/client';
import { COOKIE, database, saveSchema, SESSION_SECONDS, sessionToken, tokenHash, validToken } from '../../../server/workspace';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';
const headers = { 'Cache-Control': 'private, no-store', 'Vary': 'Cookie' };
const json = (body: unknown, status = 200) => Response.json(body, { status, headers });
function sameOrigin(request: Request) {
  // Next may normalize request.url to its internal listener. Validate the browser
  // Origin against Host, never a client-supplied forwarded-host header.
  try {
    const origin = new URL(request.headers.get('origin') || '');
    const protocol = process.env.VERCEL ? 'https:' : new URL(request.url).protocol;
    return origin.host === request.headers.get('host') && origin.protocol === protocol &&
      request.headers.get('sec-fetch-site') !== 'cross-site';
  } catch { return false; }
}
async function identity() {
  const token = (await cookies()).get(COOKIE)?.value;
  return validToken(token) ? tokenHash(token!) : null;
}
async function boundedBody(request: Request) {
  if (!request.headers.get('content-type')?.startsWith('application/json')) throw Error('Invalid body');
  const reader = request.body?.getReader();
  if (!reader) throw Error('Missing body');
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 1_000_000) { await reader.cancel(); throw Error('Oversized body'); }
      chunks.push(value);
    }
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } finally { reader.releaseLock(); }
}

// POST opens a private, browser-linked workspace without placing credentials in JavaScript.
export async function POST(request: Request) {
  if (!sameOrigin(request)) return json({ detail: 'Same-origin request required.' }, 403);
  try {
    const sql = database();
    const id = await identity();
    if (id) {
      const rows = await sql`SELECT snapshot, revision, legacy_tracker_items FROM interniq_workspaces WHERE session_hash = ${id} AND expires_at > now()`;
      if (rows.length) {
        if (rows[0].snapshot) {
          await syncPythonTrackerRecords(id, rows[0].revision, rows[0].snapshot);
          rows[0].snapshot.trackerItems = await trackerRecords(id);
        }
        return json({ snapshot: rows[0].snapshot, revision: rows[0].revision, legacyTrackerItems: rows[0].legacy_tracker_items });
      }
    }
    const token = sessionToken();
    await sql`DELETE FROM interniq_workspaces WHERE expires_at <= now()`;
    await sql`INSERT INTO interniq_workspaces (session_hash) VALUES (${tokenHash(token)})`;
    (await cookies()).set(COOKIE, token, {
      httpOnly: true, secure: !!process.env.VERCEL || new URL(request.url).protocol === 'https:', sameSite: 'strict', path: '/', maxAge: SESSION_SECONDS,
    });
    return json({ snapshot: null, revision: 0 });
  } catch { return json({ detail: 'Workspace storage is unavailable. Retry in a moment.' }, 503); }
}

export async function GET() {
  try {
    const id = await identity();
    if (!id) return json({ detail: 'Open your private workspace first.' }, 401);
    const rows = await database()`SELECT snapshot, revision, legacy_tracker_items FROM interniq_workspaces WHERE session_hash = ${id} AND expires_at > now()`;
    if (rows.length && rows[0].snapshot) {
      await syncPythonTrackerRecords(id, rows[0].revision, rows[0].snapshot);
      rows[0].snapshot.trackerItems = await trackerRecords(id);
    }
    return rows.length ? json({ snapshot: rows[0].snapshot, revision: rows[0].revision, legacyTrackerItems: rows[0].legacy_tracker_items }) : json({ detail: 'Workspace expired. Reload to open a new workspace.' }, 401);
  } catch { return json({ detail: 'Workspace storage is unavailable.' }, 503); }
}

export async function PUT(request: Request) {
  if (!sameOrigin(request)) return json({ detail: 'Same-origin request required.' }, 403);
  let payload;
  try { payload = saveSchema.parse(await boundedBody(request)); }
  catch { return json({ detail: 'Workspace data is invalid or exceeds the storage limit.' }, 422); }
  try {
    const id = await identity();
    if (!id) return json({ detail: 'Workspace session expired. Reload before saving.' }, 401);
    payload.snapshot.trackerItems = await trackerRecords(id);
    const listings = await mergeListings(payload.snapshot.sources);
    for (const packet of Object.values(payload.snapshot.packets)) {
      packet.approved = false;
      const listing = listings.find(item => item.id === packet.opportunityId);
      if (!listing || !validPacketSeal(id, payload.snapshot.profile, listing, packet)) {
        packet.profileFactsVerified = false;
        packet.audit = ['Recheck this packet against the current confirmed profile.'];
      }
    }
    const rows = await database()`UPDATE interniq_workspaces
      SET snapshot = ${JSON.stringify(payload.snapshot)}::jsonb, revision = revision + 1, updated_at = now()
      WHERE session_hash = ${id} AND revision = ${payload.revision} AND expires_at > now()
      RETURNING revision`;
    return rows.length ? json(rows[0]) : json({ detail: 'Workspace changed in another tab or expired. Reload before continuing.' }, 409);
  } catch { return json({ detail: 'Changes could not be saved. Keep this tab open and retry.' }, 503); }
}

export async function DELETE(request: Request) {
  if (!sameOrigin(request)) return json({ detail: 'Same-origin request required.' }, 403);
  try {
    const id = await identity();
    const pythonUrl = getPythonBackendUrl();
    if (pythonUrl && id) {
      const cleanup = await fetch(`${pythonUrl}/api/workspaces/${encodeURIComponent(id.slice(0, 32))}`, {
        method: 'DELETE',
        headers: workspaceServiceHeaders(id),
        redirect: 'error',
        cache: 'no-store',
        signal: AbortSignal.timeout(8_000),
      });
      if (!cleanup.ok) {
        return json(
          { detail: 'Backend cleanup is incomplete. Your workspace access is retained so you can retry deletion.' },
          503,
        );
      }
    }
    if (id) await database()`DELETE FROM interniq_workspaces WHERE session_hash = ${id}`;
    (await cookies()).delete(COOKIE);
    return json({ deleted: true });
  } catch { return json({ detail: 'Workspace could not be deleted. Retry.' }, 503); }
}
