import { z } from 'zod';
import { draftAuthoritative, rankAuthoritative } from '../engine';
import { fingerprint, sealPacket } from '../packetSeal';
import { profileSchema, resolveListingFromSnapshot, runSchema } from '../portal';
import { readJson, RequestInputError, sameOrigin, trackerRecords } from '../records';
import { buildTrackerRecord, deterministicOperationKey, persistTrackerRecordToNeon } from '../trackerPersistence';
import { getPythonBackendUrl, getWorkspaceContext } from './client';
import { buildPacketsMap, deriveProfileId, mapSourceVerification } from './mapping';
import type { ListingSource, TailoredPacket, TrackerItem } from '../../types';

/** Review is scoped to the cookie owner and the currently saved profile revision. */
export async function reviewRun(request: Request, runId: string, action: 'edit' | 'resume') {
  const pythonUrl = getPythonBackendUrl();
  if (action === 'edit') {
    if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
    if (!pythonUrl) {
      return Response.json({ detail: 'Python backend URL is required for graph run edits.' }, { status: 503 });
    }
    const body = z
      .object({
        opportunityId: z.string().min(1).max(160),
        tailoredBullets: z.array(z.string().max(4000)).max(12),
        coverLetter: z.string().min(1).max(16_000),
        profile: profileSchema.optional(),
      })
      .parse(await readJson(request, 600_000));
    const ctx = await getWorkspaceContext();
    const stored = runSchema.parse(ctx.owner.snapshot);
    if (body.profile && fingerprint(body.profile) !== fingerprint(stored.profile)) {
      throw new RequestInputError('Save your current profile before reviewing this run.', 409);
    }
    const profileId = deriveProfileId(stored.profile, ctx.workspaceId);
    const upstream = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(runId)}/edit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...ctx.headers },
      body: JSON.stringify({
        opportunity_id: body.opportunityId,
        tailored_bullets: body.tailoredBullets,
        cover_letter: body.coverLetter,
        profile_id: profileId,
      }),
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(12_000)]),
    });
    const resJson = await upstream.json().catch(() => ({ detail: 'Packet edit failed.' }));
    if (!upstream.ok) return Response.json(resJson, { status: upstream.status });
    const snapshotCtx = ctx.owner.snapshot as { sources?: typeof stored.sources };
    const listing = await resolveListingFromSnapshot(snapshotCtx, body.opportunityId);
    if (!listing) throw new RequestInputError('Listing unavailable.', 404);
    const mapped = buildPacketsMap({ [body.opportunityId]: resJson.packet || {} }, runId)[body.opportunityId];
    return Response.json(sealPacket(ctx.owner.id, stored.profile, listing, {
      ...mapped, ...resJson, generationMetadata: { backend: 'user_edit', fallback: false }, runId,
    }));
  }

  if (action === 'resume') {
    if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
    if (!pythonUrl) {
      return Response.json({ detail: 'Python backend URL is required for graph pause/resume.' }, { status: 503 });
    }
    const body = z
      .object({
        opportunityId: z.string().min(1).max(160),
        userDecision: z.enum(['approve', 'reject']),
        action: z.enum(['save_draft', 'update_tracker']).default('save_draft'),
        packetVersion: z.number().int().positive(),
        profile: profileSchema.optional(),
      })
      .parse(await readJson(request, 600_000));
    const ctx = await getWorkspaceContext();
    const stored = runSchema.parse(ctx.owner.snapshot);
    if (body.profile && fingerprint(body.profile) !== fingerprint(stored.profile)) {
      throw new RequestInputError('Save your current profile before reviewing this run.', 409);
    }
    const profileId = deriveProfileId(stored.profile, ctx.workspaceId);
    let approvedListing: ListingSource | null = null;
    let verifiedPacket: TailoredPacket | null = null;
    if (body.userDecision === 'approve') {
      const snapshotCtx = ctx.owner.snapshot as { sources?: typeof stored.sources };
    const listing = await resolveListingFromSnapshot(snapshotCtx, body.opportunityId);
      if (!listing) throw new RequestInputError('Listing unavailable.', 404);
      const current = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(runId)}`, {
        headers: ctx.headers,
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.timeout(8_000),
      });
      if (!current.ok) throw new RequestInputError('Run unavailable in this workspace.', current.status);
      const state = await current.json();
      if (state.packetVersions?.[body.opportunityId] !== body.packetVersion) {
        throw new RequestInputError('Stale packet version. Re-verify before confirming.', 409);
      }
      const packet = buildPacketsMap(state.packets || {}, runId)[body.opportunityId];
      if (!packet) throw new RequestInputError('Review a packet before confirming.', 409);
      const [checked] = await rankAuthoritative(stored.profile, [listing]);
      if (checked.eligible !== 'ELIGIBLE' || checked.scamSignal) {
        throw new RequestInputError('Current eligibility or safety checks block approval.', 409);
      }
      const audited = await draftAuthoritative(stored.profile, listing, {
        tailoredBullets: packet.tailoredBullets,
        coverLetter: packet.coverLetter,
      });
      if (!audited.profileFactsVerified) {
        throw new RequestInputError(
          `Unsupported claims block approval: ${audited.audit?.slice(0, 3).join(' · ') || 'Review the packet evidence.'}`,
          409,
        );
      }
      approvedListing = listing;
      verifiedPacket = {
        ...sealPacket(ctx.owner.id, stored.profile, listing, { ...audited, sourceVerification: packet.sourceVerification }),
        approved: true,
        version: body.packetVersion,
      };
    }
    const upstream = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(runId)}/resume`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...ctx.headers },
      body: JSON.stringify({
        run_id: runId,
        opportunity_id: body.opportunityId,
        user_decision: body.userDecision,
        action: body.action,
        packet_version: body.packetVersion,
        profile_id: profileId,
      }),
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(15_000)]),
    });
    if (!upstream.ok) {
      const err = await upstream.json().catch(() => ({ detail: 'Resume failed.' }));
      return Response.json(err, { status: upstream.status });
    }
    const text = await upstream.text();
    const events = text
      .split('\n\n')
      .map(record => record.split('\n').find(line => line.startsWith('data: ')))
      .filter((line): line is string => Boolean(line))
      .map((line) => JSON.parse(line.slice(6)) as Record<string, unknown>);
    const lastProgress = [...events].reverse().find((ev) => ev.type === 'progress');
    const errEvent = events.find((ev) => ev.type === 'error');
    if (errEvent) {
      return Response.json({ detail: errEvent.message || 'Resume failed.' }, { status: 422 });
    }

    const recorded = lastProgress?.completion_status === 'recorded' && typeof lastProgress.recorded_event_id === 'string';
    if (body.userDecision === 'approve' && !recorded) {
      const detail = lastProgress?.completion_status === 'source_refresh_required'
        ? 'The source could not be verified against the prepared packet or has changed. Refresh discovery and review a new packet before approval.'
        : 'The backend did not record approval. Reload the run and review its current eligibility, source freshness and claim audit.';
      return Response.json({ detail, runId }, { status: 409 });
    }
    if (recorded && approvedListing && verifiedPacket) {
      const checks = lastProgress?.source_verification as Record<string, unknown> | undefined;
      const latest = mapSourceVerification(checks?.[approvedListing.id]);
      if (latest) verifiedPacket = sealPacket(ctx.owner.id, stored.profile, approvedListing, { ...verifiedPacket, sourceVerification: latest });
    }
    let trackerRecord: TrackerItem | null = null;
    if (recorded && body.userDecision === 'approve' && approvedListing && verifiedPacket && process.env.DATABASE_URL) {
      const targetStatus = body.action === 'update_tracker' ? 'Applied' : 'Packet Approved';
      const currentItem = (await trackerRecords(ctx.owner.id)).find((item) => item.opportunityId === approvedListing!.id);
      const record = buildTrackerRecord({
        listing: approvedListing,
        profile: stored.profile,
        status: targetStatus,
        packet: verifiedPacket,
        current: currentItem,
      });
      const opKey = deterministicOperationKey(`resume:${ctx.owner.id}:${runId}:${approvedListing.id}:${body.action}:${body.packetVersion}`);
      const reqHash = fingerprint({ opportunityId: approvedListing.id, status: targetStatus, packet: verifiedPacket });
      const saved = await persistTrackerRecordToNeon({
        sessionHash: ctx.owner.id,
        revision: ctx.owner.revision,
        operationKey: opKey,
        requestHash: reqHash,
        record,
      });
      if (saved.status !== 'ok' && saved.status !== 'replay') {
        throw new RequestInputError('Workspace changed during review. Reload and verify your tracker state.', 409);
      }
      trackerRecord = saved.record;
    }

    return Response.json({
      runId,
      status: lastProgress?.completion_status || 'complete',
      recordedEventId: lastProgress?.recorded_event_id || null,
      trackerRecord,
    });
  }

  return Response.json({ detail: 'Review action unavailable.' }, { status: 404 });
}
