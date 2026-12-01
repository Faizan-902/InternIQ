import { z } from 'zod';
import { ownedWorkspace, sameOrigin, readJson, RequestInputError } from '../../../server/records';
import { fingerprint, sealPacket } from '../../../server/packetSeal';
import { draftAuthoritative, rankAuthoritative } from '../../../server/engine';
import { extractResume, sampleResume } from '../../../server/resume';
import { importSources, mergeListings, packetSchema, resolveListingFromSnapshot, runSchema } from '../../../server/portal';
import { revalidateLiveListing } from '../../../server/jobBoards';
import { reviewRun } from '../../../server/workflow/review';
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
  const pythonUrl = getPythonBackendUrl();
  try {
    if (path === 'profile/upload') {
      const data = await request.formData();
      const file = data.get('file');
      if (!(file instanceof File)) throw new RequestInputError('Choose a résumé to upload.', 422);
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
      const input = z
        .object({
          url: z.string().min(1).max(4000),
          source: z.enum(['catalog', 'csv', 'url', 'greenhouse', 'lever']).optional(),
          sourceRecordId: z.string().max(160).optional(),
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
      return streamVerificationDiscovery(profile, sources, request.signal);
    }

    const review = path.match(/^agent\/runs\/([^/]+)\/(edit|resume)$/);
    if (review) return await reviewRun(request, review[1], review[2] as 'edit' | 'resume');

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
      const selected = await resolveListingFromSnapshot(owner.snapshot, opportunityId);
      if (!selected) return Response.json({ detail: 'Listing unavailable.' }, { status: 404 });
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
