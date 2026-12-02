import { z } from 'zod';
import { resolveListingFromSnapshot, runSchema } from '../../../../server/portal';
import { draftAuthoritative, rankAuthoritative } from '../../../../server/engine';
import { ownedWorkspace, sameOrigin, trackerRecords, readJson, RequestInputError } from '../../../../server/records';
import { fingerprint, sealPacket } from '../../../../server/packetSeal';
import { forwardTrackerRecordToPython } from '../../../../server/trackerPersistence';
import { database } from '../../../../server/workspace';
import type { TrackerItem } from '../../../../types';
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';
const json = (body: unknown, status = 200) => Response.json(body, { status, headers: { 'Cache-Control': 'private, no-store' } });
const input = z.object({
  opportunityId: z.string().min(1).max(160),
  status: z.enum(['Saved', 'Preparing', 'Packet Approved', 'Applied', 'Shortlisted', 'Interview', 'Offer', 'Rejected', 'Withdrawn']),
  confirmed: z.literal(true), operationKey: z.string().uuid(),
  packet: z.object({ tailoredBullets: z.array(z.string().max(4000)).max(12), coverLetter: z.string().max(16000) }).optional(),
  notes: z.string().max(1000).optional(),
});

export async function POST(request: Request) {
  if (!sameOrigin(request)) return json({ detail: 'Same-origin request required.' }, 403);
  try {
    const owner = await ownedWorkspace();
    if (!owner) return json({ detail: 'Open your workspace before recording a decision.' }, 401);
    const value = input.parse(await readJson(request));
    if (process.env.NODE_ENV === 'production' && ['Packet Approved', 'Applied'].includes(value.status)) {
      return json({ detail: 'Review and confirm the packet through its durable workflow before recording this action.' }, 409);
    }
    const requestHash = fingerprint(value);
    const current = (await trackerRecords(owner.id)).find(item => item.opportunityId === value.opportunityId);
    const repeated = await database()`SELECT response, request_hash FROM interniq_tracker_operations WHERE session_hash = ${owner.id} AND operation_key = ${value.operationKey}`;
    if (repeated.length && repeated[0].response.deleted) return json({ detail: 'This record was deleted. Start a new confirmed decision to save it again.' }, 409);
    if (repeated.length) return repeated[0].request_hash === requestHash ? json(repeated[0].response) : json({ detail: 'This confirmation key belongs to a different decision.' }, 409);
    const context = runSchema.parse(owner.snapshot);
    const listing = await resolveListingFromSnapshot(owner.snapshot as { sources?: typeof context.sources }, value.opportunityId);
    if (!listing) return json({ detail: 'Listing unavailable.' }, 404);
    const requiresAudit = value.status === 'Packet Approved' || value.status === 'Applied';
    let verifiedPacket = current?.packetSnapshot;
    if (requiresAudit) {
      if (!value.packet) return json({ detail: 'Review a packet before confirming.' }, 409);
      // Never trust the stored/client eligibility, risk or profileFactsVerified booleans.
      const [checked] = await rankAuthoritative(context.profile, [listing]);
      if (checked.eligible !== 'ELIGIBLE' || checked.scamSignal) return json({ detail: 'Current eligibility or safety checks block this action.' }, 409);
      verifiedPacket = await draftAuthoritative(context.profile, listing, value.packet);
      if (!verifiedPacket.profileFactsVerified) return json({ detail: 'Unsupported claims block approval.', audit: verifiedPacket.audit }, 409);
      verifiedPacket = sealPacket(owner.id, context.profile, listing, { ...verifiedPacket, approved: true });
    }
    if (['Shortlisted', 'Interview', 'Offer', 'Rejected', 'Withdrawn'].includes(value.status) && !current?.appliedConfirmedAt) {
      return json({ detail: 'Confirm the application before recording a later application stage.' }, 409);
    }
    const timestamp = new Date().toISOString();
    const record: TrackerItem = {
      id: listing.id, opportunityId: listing.id, company: listing.company, role: listing.role,
      status: value.status, timestamp, confirmedAt: timestamp, deadline: listing.deadlineDate || 'Unverified', deadlineDate: listing.deadlineDate,
      notes: value.notes ?? current?.notes, packetSnapshot: verifiedPacket,
      appliedConfirmedAt: value.status === 'Applied' ? (current?.appliedConfirmedAt || timestamp) : current?.appliedConfirmedAt,
      resumeProfile: { name: context.profile.name, email: context.profile.email, degree: context.profile.degree, branch: context.profile.branch, graduationYear: context.profile.graduationYear, skills: context.profile.skills },
    };
    // Recheck ownership and workspace revision after remote verification, in the write.
    const rows = await database()`WITH owner AS (
      SELECT session_hash FROM interniq_workspaces
      WHERE session_hash = ${owner.id} AND revision = ${owner.revision} AND expires_at > now() FOR UPDATE
    ), claimed AS (
      INSERT INTO interniq_tracker_operations(session_hash, operation_key, request_hash, response)
      SELECT session_hash, ${value.operationKey}, ${requestHash}, ${JSON.stringify(record)}::jsonb FROM owner
      ON CONFLICT(session_hash, operation_key) DO NOTHING RETURNING response
    ), written AS (
      INSERT INTO interniq_tracker_records(session_hash, opportunity_id, record, operation_key)
      SELECT ${owner.id}, ${listing.id}, response, ${value.operationKey} FROM claimed
      ON CONFLICT(session_hash, opportunity_id) DO UPDATE SET record = EXCLUDED.record, operation_key = EXCLUDED.operation_key, updated_at = now()
      RETURNING record
    ) SELECT record FROM written`;
    if (rows.length) {
      await forwardTrackerRecordToPython({
        sessionHash: owner.id,
        opportunityId: listing.id,
        company: listing.company,
        role: listing.role,
        status: value.status,
        operationKey: value.operationKey,
        notes: value.notes,
      });
      return json(rows[0].record);
    }
    const existing = await database()`SELECT response, request_hash FROM interniq_tracker_operations WHERE session_hash = ${owner.id} AND operation_key = ${value.operationKey}`;
    if (existing.length && existing[0].request_hash === requestHash) return json(existing[0].response);
    return json({ detail: 'Workspace changed during review. Save and try again.' }, 409);
  } catch (error) {
    return json({ detail: error instanceof z.ZodError ? 'Invalid decision data.' : error instanceof RequestInputError ? error.message : 'The decision could not be recorded. Save your workspace and retry.' }, error instanceof z.ZodError ? 422 : error instanceof RequestInputError ? error.status : 503);
  }
}

export async function PATCH(request: Request) {
  if (!sameOrigin(request)) return json({ detail: 'Same-origin request required.' }, 403);
  try {
  const owner = await ownedWorkspace();
  if (!owner) return json({ detail: 'Workspace unavailable.' }, 401);
  const value = z.object({ opportunityId: z.string().max(160), notes: z.string().max(1000) }).safeParse(await readJson(request));
  if (!value.success) return json({ detail: 'Invalid notes.' }, 422);
  const rows = await database()`UPDATE interniq_tracker_records SET record = jsonb_set(record, '{notes}', ${JSON.stringify(value.data.notes)}::jsonb), updated_at = now() WHERE session_hash = ${owner.id} AND opportunity_id = ${value.data.opportunityId} RETURNING record`;
  return rows.length ? json(rows[0].record) : json({ detail: 'Record not found.' }, 404);
  } catch (error) { return json({ detail: 'Notes could not be saved.' }, error instanceof RequestInputError ? error.status : 503); }
}

export async function DELETE(request: Request) {
  if (!sameOrigin(request)) return json({ detail: 'Same-origin request required.' }, 403);
  try {
  const owner = await ownedWorkspace();
  if (!owner) return json({ detail: 'Workspace unavailable.' }, 401);
  const value = z.object({ opportunityId: z.string().max(160), confirmed: z.literal(true) }).safeParse(await readJson(request));
  if (!value.success) return json({ detail: 'Confirm deletion.' }, 422);
  const sql = database();
  await sql.transaction([
    sql`DELETE FROM interniq_tracker_records WHERE session_hash = ${owner.id} AND opportunity_id = ${value.data.opportunityId}`,
    sql`UPDATE interniq_tracker_operations SET response = jsonb_build_object('deleted', true, 'opportunityId', ${value.data.opportunityId}::text) WHERE session_hash = ${owner.id} AND response->>'opportunityId' = ${value.data.opportunityId}`,
  ]);
  return json({ deleted: true });
  } catch (error) { return json({ detail: 'The record could not be deleted.' }, error instanceof RequestInputError ? error.status : 503); }
}
