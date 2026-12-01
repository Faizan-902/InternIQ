import { z } from 'zod';
import { ownedWorkspace, sameOrigin } from '../../../server/records';
import { fingerprint, sealPacket } from '../../../server/packetSeal';
import { draftAuthoritative, rankAuthoritative } from '../../../server/engine';
import { extractResume, sampleResume } from '../../../server/resume';
import { importSources, mergeListings, packetSchema, profileSchema, runSchema } from '../../../server/portal';
import { deriveProfileId } from '../../../server/workflow/mapping';
import { getPythonBackendUrl, getWorkspaceContext } from '../../../server/workflow/client';
import { streamPythonGraph, streamVerificationDiscovery } from '../../../server/workflow/stream';
import type { StudentProfile } from '../../../types';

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
  const pythonUrl = getPythonBackendUrl();
  if (path === 'health') {
    if (!pythonUrl) {
      return Response.json({
        status: 'healthy',
        engine: 'Python ranker_v2 and claim verifier',
        verificationConfigured: Boolean(process.env.INTERNIQ_ENGINE_URL && process.env.INTERNIQ_ENGINE_SECRET),
      });
    }
    try {
      const res = await fetch(`${pythonUrl}/api/health`, { signal: AbortSignal.timeout(5_000) });
      const data = await res.json().catch(() => null);
      return Response.json(
        { status: res.ok ? 'healthy' : 'degraded', engine: 'InternIQ Python LangGraph', backend: data },
        { status: res.ok ? 200 : 503 },
      );
    } catch {
      return Response.json({ status: 'degraded', engine: 'InternIQ Python LangGraph', detail: 'Backend unreachable' }, { status: 503 });
    }
  }
  if (path === 'opportunities') {
    try {
      const owner = await ownedWorkspace();
      const context = owner?.snapshot ? runSchema.parse(owner.snapshot) : { profile: emptyProfile, sources: [] };
      return Response.json(await rankAuthoritative(context.profile, mergeListings(context.sources)));
    } catch {
      return Response.json({ detail: 'Python verification is unavailable. Please retry later.' }, { status: 503 });
    }
  }

  const runMatch = path.match(/^agent\/runs\/([^/]+)$/);
  if (runMatch && pythonUrl) {
    const ctx = await getWorkspaceContext();
    const res = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(runMatch[1])}`, {
      headers: ctx.headers,
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(8_000)]),
    });
    const body = await res.json().catch(() => ({ detail: 'Run check failed.' }));
    return Response.json(body, { status: res.status });
  }
  return Response.json({ detail: 'Endpoint not found.' }, { status: 404 });
}

export async function POST(request: Request, { params }: Context) {
  const path = (await params).segments.join('/');
  const pythonUrl = getPythonBackendUrl();
  try {
    if (path === 'profile/upload') {
      const data = await request.formData();
      const file = data.get('file');
      if (!(file instanceof File)) throw new Error('Choose a résumé to upload.');
      return Response.json(await extractResume(file));
    }
    if (path === 'profile/sample') return Response.json(await extractResume(await sampleResume()));
    if (path === 'sources/ingest') {
      const input = z.object({
        url: z.string().max(4000).optional(),
        csv_text: z.string().max(512_000).optional(),
        description: z.string().max(4000).optional(),
      }).parse(await request.json());
      return Response.json({ sources: await importSources(input) });
    }
    if (path === 'agent/run') {
      const { profile, sources } = runSchema.parse(await request.json());
      if (pythonUrl) {
        return await streamPythonGraph(pythonUrl, profile, sources, request.signal);
      }
      return streamVerificationDiscovery(profile, sources, request.signal);
    }

    const editMatch = path.match(/^agent\/runs\/([^/]+)\/edit$/);
    if (editMatch) {
      if (!pythonUrl) {
        return Response.json({ detail: 'Python backend URL is required for graph run edits.' }, { status: 503 });
      }
      const runId = editMatch[1];
      const body = z.object({
        opportunityId: z.string().min(1).max(160),
        tailoredBullets: z.array(z.string().max(4000)).max(12),
        coverLetter: z.string().min(1).max(16_000),
        profile: profileSchema.optional(),
      }).parse(await request.json());
      const ctx = await getWorkspaceContext();
      const profileId = body.profile ? deriveProfileId(body.profile, ctx.workspaceId) : undefined;
      const upstream = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(runId)}/edit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...ctx.headers },
        body: JSON.stringify({
          opportunity_id: body.opportunityId,
          tailored_bullets: body.tailoredBullets,
          cover_letter: body.coverLetter,
          profile_id: profileId,
        }),
        signal: AbortSignal.any([request.signal, AbortSignal.timeout(12_000)]),
      });
      const resJson = await upstream.json().catch(() => ({ detail: 'Packet edit failed.' }));
      return Response.json(resJson, { status: upstream.status });
    }

    const resumeMatch = path.match(/^agent\/runs\/([^/]+)\/resume$/);
    if (resumeMatch) {
      if (!pythonUrl) {
        return Response.json({ detail: 'Python backend URL is required for graph pause/resume.' }, { status: 503 });
      }
      const runId = resumeMatch[1];
      const body = z.object({
        opportunityId: z.string().min(1).max(160),
        userDecision: z.enum(['approve', 'reject']),
        action: z.enum(['save_draft', 'update_tracker']).default('save_draft'),
        packetVersion: z.number().int().positive().optional(),
        profile: profileSchema.optional(),
      }).parse(await request.json());
      const ctx = await getWorkspaceContext();
      const profileId = body.profile ? deriveProfileId(body.profile, ctx.workspaceId) : undefined;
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

    if (path === 'drafts/generate' || path === 'drafts/verify') {
      if (!sameOrigin(request)) return Response.json({ detail: 'Same-origin request required.' }, { status: 403 });
      const owner = await ownedWorkspace();
      if (!owner?.snapshot) return Response.json({ detail: 'Save your workspace before preparing a packet.' }, { status: 401 });
      const stored = runSchema.parse(owner.snapshot);
      const { profile, opportunityId, tailoredBullets, coverLetter } = packetSchema.parse(await request.json());
      if (!profile.resumeParsed) return Response.json({ detail: 'Upload a résumé before preparing a packet.' }, { status: 409 });
      if (fingerprint(stored.profile) !== fingerprint(profile)) {
        return Response.json({ detail: 'Save current profile facts before preparing a packet.' }, { status: 409 });
      }
      const selected = mergeListings(stored.sources).find((source) => source.id === opportunityId);
      if (!selected) return Response.json({ detail: 'Listing unavailable.' }, { status: 404 });
      const edits = path === 'drafts/verify'
        ? { tailoredBullets: tailoredBullets ?? [], coverLetter: coverLetter ?? '' } : undefined;
      if (edits && !edits.coverLetter.trim()) throw new Error('The cover letter is empty.');
      return Response.json(sealPacket(owner.id, profile, selected, await draftAuthoritative(profile, selected, edits)));
    }
    return Response.json({ detail: 'Endpoint not found.' }, { status: 404 });
  } catch (error) {
    const detail = error instanceof z.ZodError ? 'The submitted data is incomplete or invalid.'
      : error instanceof Error ? error.message : 'The request could not be processed.';
    return Response.json({ detail }, { status: 422 });
  }
}
