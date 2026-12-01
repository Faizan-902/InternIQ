import { z } from 'zod';
import { draftAuthoritative, rankAuthoritative } from '../engine';
import { fingerprint, sealPacket } from '../packetSeal';
import { mergeListings, profileSchema, runSchema } from '../portal';
import { readJson, RequestInputError, sameOrigin } from '../records';
import { getPythonBackendUrl, getWorkspaceContext } from './client';
import { buildPacketsMap, deriveProfileId } from './mapping';

/** Review is scoped to the cookie owner and the currently saved profile revision. */
export async function reviewRun(request: Request, runId: string, action: 'edit' | 'resume') {
  const pythonUrl = getPythonBackendUrl();
    if (action === 'edit') {
      if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
      if (!pythonUrl) {
        return Response.json({ detail: 'Python backend URL is required for graph run edits.' }, { status: 503 });
      }
      const body = z.object({
        opportunityId: z.string().min(1).max(160),
        tailoredBullets: z.array(z.string().max(4000)).max(12),
        coverLetter: z.string().min(1).max(16_000),
        profile: profileSchema.optional(),
      }).parse(await readJson(request, 600_000));
      const ctx = await getWorkspaceContext();
      const stored = runSchema.parse(ctx.owner.snapshot);
      if (body.profile && fingerprint(body.profile) !== fingerprint(stored.profile)) throw new RequestInputError('Save your current profile before reviewing this run.', 409);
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
        cache: 'no-store', redirect: 'error',
        signal: AbortSignal.any([request.signal, AbortSignal.timeout(12_000)]),
      });
      const resJson = await upstream.json().catch(() => ({ detail: 'Packet edit failed.' }));
      if (!upstream.ok) return Response.json(resJson, { status: upstream.status });
      const listing = mergeListings(stored.sources).find(item => item.id === body.opportunityId);
      if (!listing) throw new RequestInputError('Listing unavailable.', 404);
      const mapped = buildPacketsMap({ [body.opportunityId]: resJson.packet || {} }, runId)[body.opportunityId];
      const sealed = sealPacket(ctx.owner.id, stored.profile, listing, {
        ...mapped, ...resJson, generationMetadata: { backend: 'user_edit', fallback: false }, runId,
      });
      return Response.json(sealed);
    }

    if (action === 'resume') {
      if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
      if (!pythonUrl) {
        return Response.json({ detail: 'Python backend URL is required for graph pause/resume.' }, { status: 503 });
      }
      const body = z.object({
        opportunityId: z.string().min(1).max(160),
        userDecision: z.enum(['approve', 'reject']),
        action: z.enum(['save_draft', 'update_tracker']).default('save_draft'),
        packetVersion: z.number().int().positive(),
        profile: profileSchema.optional(),
      }).parse(await readJson(request, 600_000));
      const ctx = await getWorkspaceContext();
      const stored = runSchema.parse(ctx.owner.snapshot);
      if (body.profile && fingerprint(body.profile) !== fingerprint(stored.profile)) throw new RequestInputError('Save your current profile before reviewing this run.', 409);
      const profileId = deriveProfileId(stored.profile, ctx.workspaceId);
      if (body.userDecision === 'approve') {
        const listing = mergeListings(stored.sources).find(item => item.id === body.opportunityId);
        if (!listing) throw new RequestInputError('Listing unavailable.', 404);
        const current = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(runId)}`, {
          headers: ctx.headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(8_000),
        });
        if (!current.ok) throw new RequestInputError('Run unavailable in this workspace.', current.status);
        const state = await current.json();
        if (state.packetVersions?.[body.opportunityId] !== body.packetVersion) throw new RequestInputError('Stale packet version. Re-verify before confirming.', 409);
        const packet = buildPacketsMap(state.packets || {}, runId)[body.opportunityId];
        if (!packet) throw new RequestInputError('Review a packet before confirming.', 409);
        const [checked] = await rankAuthoritative(stored.profile, [listing]);
        if (checked.eligible !== 'ELIGIBLE' || checked.scamSignal) throw new RequestInputError('Current eligibility or safety checks block approval.', 409);
        const audited = await draftAuthoritative(stored.profile, listing, { tailoredBullets: packet.tailoredBullets, coverLetter: packet.coverLetter });
        if (!audited.profileFactsVerified) throw new RequestInputError(`Unsupported claims block approval: ${audited.audit?.slice(0, 3).join(' · ') || 'Review the packet evidence.'}`, 409);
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
        cache: 'no-store', redirect: 'error',
        signal: AbortSignal.any([request.signal, AbortSignal.timeout(15_000)]),
      });
      if (!upstream.ok) {
        const err = await upstream.json().catch(() => ({ detail: 'Resume failed.' }));
        return Response.json(err, { status: upstream.status });
      }
      const text = await upstream.text();
      const events = text
        .split('\n\n')
        .filter((line) => line.startsWith('data: '))
        .map((line) => JSON.parse(line.slice(6)) as Record<string, unknown>);
      const lastProgress = [...events].reverse().find((ev) => ev.type === 'progress');
      const errEvent = events.find((ev) => ev.type === 'error');
      if (errEvent) {
        return Response.json({ detail: errEvent.message || 'Resume failed.' }, { status: 422 });
      }
      return Response.json({
        runId,
        status: lastProgress?.completion_status || 'complete',
        recordedEventId: lastProgress?.recorded_event_id || null,
      });
    }

  return Response.json({ detail: 'Review action unavailable.' }, { status: 404 });
}
