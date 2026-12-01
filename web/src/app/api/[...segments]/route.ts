import { z } from 'zod';
import { ownedWorkspace, sameOrigin } from '../../../server/records';
import { fingerprint, sealPacket } from '../../../server/packetSeal';
import { extractResume, sampleResume } from '../../../server/resume';
import { importSources, mergeListings, packetSchema, runSchema } from '../../../server/portal';
import { rankAuthoritative, draftAuthoritative } from '../../../server/engine';
import { catalog } from '../../../server/catalog';
import type { AgentProgressEvent, AgentStep, StudentProfile } from '../../../types';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

type Context = { params: Promise<{ segments: string[] }> };
const emptyProfile: StudentProfile = {
  name: '', email: '', degree: '', graduationYear: null, skills: [],
  rolesPreference: [], locationsPreference: [], resumeParsed: false,
};

function streamAgent(profile: StudentProfile, sources: Awaited<ReturnType<typeof importSources>>, signal: AbortSignal) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    async start(controller) {
      const record = async (step: AgentStep, agent: string, message: string, extra?: Partial<AgentProgressEvent>) => {
        if (signal.aborted) return;
        const event = { step, agent, message, timestamp: new Date().toISOString(), ...extra };
        controller.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
        await new Promise((resolve) => setTimeout(resolve, 125));
      };
      try {
        await record('01 PERCEIVE', 'Planner', `Read ${profile.skills.length} profile skills and ${profile.rolesPreference.length} role preferences.`);
        await record('02 PLAN', 'Planner', 'Prepared the curated catalog and imported sources for evaluation.');
        const listings = mergeListings(sources);
        await record('03 ACT', 'Fetcher', `Loaded ${listings.length} opportunities from the selected sources.`);
        await record('04 OBSERVE', 'Analyzer', `Normalized and deduplicated ${listings.length} records.`);
        const opportunities = await rankAuthoritative(profile, listings);
        const flagged = opportunities.filter(item => item.scamSignal).length;
        await record('05 VET', 'Verification', `Flagged ${flagged} records for manual review.`);
        await record('06 RANK', 'Ranking', `Scored ${opportunities.length} opportunities using available profile evidence.`);
        await record('07 GENERATE', 'Document', 'Select an eligible result to prepare a Python-verified packet.');
        await record('08 APPROVE', 'Human approval', 'Waiting for the student to review and approve an application packet.');
        await record('09 RECORD', 'Tracker', 'Discovery complete. Application records require explicit confirmation.', { opportunities });
      } catch {
        if (!signal.aborted) controller.enqueue(encoder.encode('data: {"error":"Discovery could not finish."}\n\n'));
      } finally {
        try { controller.close(); } catch { /* The client disconnected. */ }
      }
    },
  });
  return new Response(body, { headers: {
    'Content-Type': 'text/event-stream; charset=utf-8',
    'Cache-Control': 'no-cache, no-transform',
    'X-Accel-Buffering': 'no',
  } });
}

export async function GET(_request: Request, { params }: Context) {
  const path = (await params).segments.join('/');
  if (path === 'health') return Response.json({ status: 'healthy', engine: 'Python ranker_v2 and claim verifier', verificationConfigured: Boolean(process.env.INTERNIQ_ENGINE_URL && process.env.INTERNIQ_ENGINE_SECRET) });
  if (path === 'opportunities') {
    try {
      const owner = await ownedWorkspace();
      const context = owner?.snapshot ? runSchema.parse(owner.snapshot) : { profile: emptyProfile, sources: [] };
      return Response.json(await rankAuthoritative(context.profile, mergeListings(context.sources)));
    }
    catch { return Response.json({ detail: 'Python verification is unavailable. Please retry later.' }, { status: 503 }); }
  }
  return Response.json({ detail: 'Endpoint not found.' }, { status: 404 });
}

export async function POST(request: Request, { params }: Context) {
  const path = (await params).segments.join('/');
  try {
    if (path === 'profile/upload') {
      const data = await request.formData();
      const file = data.get('file');
      if (!(file instanceof File)) throw new Error('Choose a résumé to upload.');
      return Response.json(await extractResume(file));
    }
    if (path === 'profile/sample') return Response.json(await extractResume(await sampleResume()));
    if (path === 'sources/ingest') {
      const input = z.object({ url: z.string().max(4000).optional(), csv_text: z.string().max(512_000).optional(), description: z.string().max(4000).optional() }).parse(await request.json());
      return Response.json({ sources: await importSources(input) });
    }
    if (path === 'agent/run') {
      const { profile, sources } = runSchema.parse(await request.json());
      return streamAgent(profile, sources, request.signal);
    }
    if (path === 'drafts/generate' || path === 'drafts/verify') {
      if (!sameOrigin(request)) return Response.json({ detail: 'Same-origin request required.' }, { status: 403 });
      const owner = await ownedWorkspace();
      if (!owner?.snapshot) return Response.json({ detail: 'Save your workspace before preparing a packet.' }, { status: 401 });
      const stored = runSchema.parse(owner.snapshot);
      const { profile, opportunityId, tailoredBullets, coverLetter } = packetSchema.parse(await request.json());
      if (!profile.resumeParsed) return Response.json({ detail: 'Upload a résumé before preparing a packet.' }, { status: 409 });
      if (fingerprint(stored.profile) !== fingerprint(profile)) return Response.json({ detail: 'Save current profile facts before preparing a packet.' }, { status: 409 });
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
