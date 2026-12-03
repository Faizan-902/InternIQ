import { z } from 'zod';
import { ownedWorkspace, sameOrigin, readJson, RequestInputError } from '../../../server/records';
import { fingerprint, sealPacket } from '../../../server/packetSeal';
import { draftAuthoritative, rankAuthoritative } from '../../../server/engine';
import { extractResume, sampleResume } from '../../../server/resume';
import { extractResumeBackend } from '../../../server/resumeBackend';
import { handlePreparation } from '../../../server/preparation';
import { importSources, mergeListings, packetSchema, resolveListingFromSnapshot, runSchema } from '../../../server/portal';
import { revalidateLiveListing } from '../../../server/jobBoards';
import { reviewRun } from '../../../server/workflow/review';
import { getPythonBackendUrl, getWorkspaceContext, readBackendJson } from '../../../server/workflow/client';
import { streamPythonGraph, streamVerificationDiscovery } from '../../../server/workflow/stream';
import type { StudentProfile } from '../../../types';
import { backendReadiness } from '../../../server/readiness';
import { handleRankingFeedback } from '../../../server/feedback';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

type Context = { params: Promise<{ segments: string[] }> };
const emptyProfile: StudentProfile = {
  name: '',
  email: '',
  degree: '',
  graduationYear: null,
  skills: [],
  rolesPreference: [],
  locationsPreference: [],
  resumeParsed: false,
  profileConfirmed: false,
  factsConfirmed: false,
};

export async function GET(request: Request, { params }: Context) {
  const path = (await params).segments.join('/');
  if (path === 'feedback') return handleRankingFeedback(request);
  const pythonUrl = getPythonBackendUrl();
  if (path === 'backend/export') {
    try {
      const ctx = await getWorkspaceContext();
      if (!pythonUrl) {
        if (process.env.NODE_ENV === 'production') throw new RequestInputError('Backend data export is not configured.', 503);
        return Response.json({ configured: false, records: null }, { headers: { 'Cache-Control': 'private, no-store' } });
      }
      const response = await fetch(`${pythonUrl}/api/workspace/export`, { headers: ctx.headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(20000) });
      if (!response.ok) throw new RequestInputError('Backend export is unavailable. Retry to include all saved records.', 503);
      return Response.json({ configured: true, records: await readBackendJson(response, 8_000_000) }, { headers: { 'Cache-Control': 'private, no-store' } });
    } catch (error) {
      return Response.json({ detail: error instanceof RequestInputError ? error.message : 'Data export unavailable.' }, { status: error instanceof RequestInputError ? error.status : 503 });
    }
  }
  if (path === 'health') {
    if (!pythonUrl) {
      return Response.json({
        status: 'unconfigured',
        ready: false,
        engine: 'Python ranker_v2 and claim verifier',
        verificationConfigured: Boolean(process.env.INTERNIQ_ENGINE_URL && process.env.INTERNIQ_ENGINE_SECRET),
      }, { status: 503 });
    }
    try {
      const res = await fetch(`${pythonUrl}/api/health?strict=true`, { cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(30_000) });
      const data = await res.json().catch(() => null);
      const ready = backendReadiness(res.ok, data);
      return Response.json(
        { status: ready ? 'healthy' : 'degraded', ready, readinessScope: 'runtime_and_configuration', hostedModelAccessVerified: false, engine: 'InternIQ Python LangGraph', backend: data },
        { status: ready ? 200 : 503 },
      );
    } catch {
      return Response.json({ status: 'degraded', engine: 'InternIQ Python LangGraph', detail: 'Backend unreachable' }, { status: 503 });
    }
  }
  if (path === 'opportunities') {
    try {
      const refresh = new URL(request.url).searchParams.get('refresh') === '1';
      const owner = await ownedWorkspace();
      const context = owner?.snapshot ? runSchema.parse(owner.snapshot) : { profile: emptyProfile, sources: [] };
      const listings = await mergeListings(context.sources, {
        profile: context.profile,
        refresh,
        signal: request.signal,
      });
      return Response.json(await rankAuthoritative(context.profile, listings));
    } catch {
      return Response.json({ detail: 'Python verification is unavailable. Please retry later.' }, { status: 503 });
    }
  }

  const eventMatch = path.match(/^agent\/runs\/([^/]+)\/events$/);
  if (eventMatch && pythonUrl) {
    try {
      const ctx = await getWorkspaceContext();
      const stored = runSchema.parse(ctx.owner.snapshot);
      return await streamPythonGraph(pythonUrl, stored.profile, stored.sources, request.signal, eventMatch[1]);
    } catch (error) {
      return Response.json({ detail: error instanceof Error ? error.message : 'Run reconnect unavailable.' }, { status: 409 });
    }
  }
  const runMatch = path.match(/^agent\/runs\/([^/]+)$/);
  if (runMatch && pythonUrl) {
    try {
      const ctx = await getWorkspaceContext();
      const res = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(runMatch[1])}`, {
        headers: ctx.headers,
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.any([request.signal, AbortSignal.timeout(8_000)]),
      });
      const body = await res.json().catch(() => ({ detail: 'Run check failed.' }));
      return Response.json(body, { status: res.status, headers: { 'Cache-Control': 'private, no-store' } });
    } catch (error) {
      return Response.json(
        { detail: error instanceof RequestInputError ? error.message : 'Run check unavailable.' },
        { status: error instanceof RequestInputError ? error.status : 503 },
      );
    }
  }
  return Response.json({ detail: 'Endpoint not found.' }, { status: 404 });
}

export async function POST(request: Request, { params }: Context) {
  const path = (await params).segments.join('/');
  if (path === 'feedback') return handleRankingFeedback(request);
  const pythonUrl = getPythonBackendUrl();
  try {
    if (path === 'preparation/create' || path === 'preparation/restore' || path === 'preparation/answer') {
      return await handlePreparation(request, path.slice('preparation/'.length) as 'create' | 'restore' | 'answer');
    }
    if (path === 'profile/upload') {
      if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
      const data = await request.formData();
      const file = data.get('file');
      if (!(file instanceof File)) throw new RequestInputError('Choose a résumé to upload.', 422);
      if (pythonUrl) return Response.json(await extractResumeBackend(file, data.get('hosted_processing_consent') === 'true', pythonUrl, request.signal));
      if (process.env.NODE_ENV === 'production') throw new RequestInputError('The AI résumé extraction service is not configured.', 503);
      try {
        return Response.json(await extractResume(file));
      } catch (err) {
        throw new RequestInputError(err instanceof Error ? err.message : 'Invalid résumé file.', 422);
      }
    }
    if (path === 'profile/sample') return Response.json(await extractResume(await sampleResume()));
    if (path === 'sources/ingest') {
      const input = z
        .object({
          url: z.string().max(4000).optional(),
          csv_text: z.string().max(512_000).optional(),
          description: z.string().max(4000).optional(),
        })
        .parse(await readJson(request, 600_000));
      try {
        return Response.json({ sources: await importSources(input) });
      } catch (err) {
        throw new RequestInputError(err instanceof Error ? err.message : 'Invalid source input.', 422);
      }
    }
    if (path === 'sources/check') {
      if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
      if (!await ownedWorkspace()) throw new RequestInputError('Open your private workspace before checking a listing.', 401);
      const input = z
        .object({
          url: z.string().min(1).max(4000),
          source: z.enum(['catalog', 'csv', 'url', 'greenhouse', 'lever', 'adzuna', 'remotive', 'himalayas']).optional(),
          sourceRecordId: z.string().max(160).optional(),
          sourceTarget: z.string().max(80).regex(/^[a-zA-Z0-9_-]+$/).optional(),
        })
        .parse(await readJson(request, 50_000));
      return Response.json(await revalidateLiveListing(input));
    }
    if (path === 'agent/run') {
      if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
      const { profile, sources, preview } = runSchema
        .extend({ preview: z.boolean().optional() })
        .parse(await readJson(request, 1_000_000));
      if (preview) return streamVerificationDiscovery(emptyProfile, [], request.signal);
      const owner = await ownedWorkspace();
      if (!owner?.snapshot) throw new RequestInputError('Open and save your private workspace first.', 401);
      const saved = runSchema.parse(owner.snapshot);
      if (fingerprint(saved) !== fingerprint({ profile, sources })) {
        throw new RequestInputError('Save your current profile and sources before discovery.', 409);
      }
      if (!(profile.profileConfirmed ?? profile.factsConfirmed)) {
        throw new RequestInputError('Confirm your profile and constraints before discovery.', 409);
      }
      if (pythonUrl) {
        return await streamPythonGraph(pythonUrl, profile, sources, request.signal);
      }
      if (process.env.NODE_ENV === 'production') throw new RequestInputError('The authoritative AI workflow service is not configured.', 503);
      return streamVerificationDiscovery(profile, sources, request.signal);
    }

    const review = path.match(/^agent\/runs\/([^/]+)\/(edit|resume)$/);
    if (review) return await reviewRun(request, review[1], review[2] as 'edit' | 'resume');

    if (path === 'agent/packet' || path === 'drafts/generate' || path === 'drafts/verify') {
      if (!sameOrigin(request)) return Response.json({ detail: 'Same-origin request required.' }, { status: 403 });
      const owner = await ownedWorkspace();
      if (!owner?.snapshot) return Response.json({ detail: 'Save your workspace before preparing a packet.' }, { status: 401 });
      const stored = runSchema.parse(owner.snapshot);
      const { profile, opportunityId, tailoredBullets, coverLetter } = packetSchema.parse(await request.json());
      if (!profile.resumeParsed) return Response.json({ detail: 'Upload a résumé before preparing a packet.' }, { status: 409 });
      if (fingerprint(stored.profile) !== fingerprint(profile)) {
        return Response.json({ detail: 'Save current profile facts before preparing a packet.' }, { status: 409 });
      }
      const selected = await resolveListingFromSnapshot(owner.snapshot, opportunityId);
      if (!selected) return Response.json({ detail: 'Listing unavailable.' }, { status: 404 });
      if (path === 'agent/packet' || path === 'drafts/generate') {
        if (!(profile.profileConfirmed ?? profile.factsConfirmed)) {
          throw new RequestInputError('Confirm your profile before preparing a packet.', 409);
        }
        if (pythonUrl) return await streamPythonGraph(pythonUrl, profile, [selected], request.signal, undefined, 'prepare_packet');
        throw new RequestInputError('The durable packet workflow service is not configured.', 503);
      }
      if (process.env.NODE_ENV === 'production') {
        throw new RequestInputError('Edit this packet through its reviewing workflow. Reopen preparation if the previous review is closed.', 409);
      }
      const edits =
        path === 'drafts/verify' ? { tailoredBullets: tailoredBullets ?? [], coverLetter: coverLetter ?? '' } : undefined;
      if (edits && !edits.coverLetter.trim()) throw new Error('The cover letter is empty.');
      return Response.json(sealPacket(owner.id, profile, selected, await draftAuthoritative(profile, selected, edits)));
    }
    return Response.json({ detail: 'Endpoint not found.' }, { status: 404 });
  } catch (error) {
    const detail = error instanceof z.ZodError ? 'The submitted data is incomplete or invalid.'
      : error instanceof Error ? error.message : 'The request could not be processed.';
    return Response.json(
      { detail: error instanceof RequestInputError ? error.message : error instanceof z.ZodError ? detail : 'The request could not be completed.' },
      { status: error instanceof RequestInputError ? error.status : error instanceof z.ZodError ? 422 : 503 },
    );
  }
}
