import { fetchLiveDiscovery } from '../catalog';
import { importSources, mergeListings } from '../portal';
import { rankAuthoritative } from '../engine';
import { sealPacket } from '../packetSeal';
import { getWorkspaceContext } from './client';
import { buildOpportunitiesFromState, buildPacketsMap, buildWorkflowPayload, mergeDiscoveredListings } from './mapping';
import { createPortalProgressEvent } from './progress';
import type { AgentProgressEvent, AgentStep, ListingSource, StudentProfile } from '../../types';

export function streamVerificationDiscovery(
  profile: StudentProfile,
  sources: Awaited<ReturnType<typeof importSources>>,
  signal: AbortSignal,
) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    async start(controller) {
      const record = (step: AgentStep, agent: string, message: string, extra?: Partial<AgentProgressEvent>) => {
        if (signal.aborted) return;
        const event = { step, agent, message, timestamp: new Date().toISOString(), degradedMode: true, ...extra };
        controller.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
      };
      try {
        const started = Date.now();
        const goalNote = profile.naturalLanguageGoal?.trim()
          ? ` | Goal: "${profile.naturalLanguageGoal.trim().slice(0, 120)}"`
          : '';
        record(
          '01 PERCEIVE',
          'Perception Agent',
          `Parsed ${profile.skills.length} skills, ${profile.degree || 'degree'}, ${profile.rolesPreference.length} target roles${goalNote}.`,
        );
        const live = await fetchLiveDiscovery({ profile, signal });
        const listings = Array.from(
          new Map([...sources.filter((s) => s.source !== 'catalog'), ...live.listings].map((s) => [s.canonicalUrl || s.url || s.id, s])).values(),
        );
        record('02 PLAN', 'Discovery Planner', `Planned live discovery across ${live.sourceHealth.length} dynamic feeds & ATS boards (${live.cached ? '5m cache' : 'live fetch'}).`, {
          sourceHealth: live.sourceHealth,
        });
        record('03 ACT', 'Live Discovery Agent', `Fetched ${listings.length} real-time openings across dynamically discovered companies (SimplifyJobs, Arbeitnow, Greenhouse, Lever, and user imports).`, {
          retrievedCount: listings.length,
          sourceHealth: live.sourceHealth,
        });
        record('04 OBSERVE', 'Normalizer Agent', `Normalized and deduplicated ${listings.length} live records with provenance.`);
        const opportunities = await rankAuthoritative(profile, listings);
        const flagged = opportunities.filter((item) => item.scamSignal).length;
        const eligibleCount = opportunities.filter((item) => item.eligible === 'ELIGIBLE').length;
        record('05 VET', 'Eligibility & Risk Agent', `Verified ${eligibleCount} eligible openings and flagged ${flagged} risk signals via Python rules.`);
        record('06 RANK', 'Ranking Agent', `Ranked ${opportunities.length} opportunities using Python ranker_v2.`, {
          durationMs: Date.now() - started,
        });
        record('07 GENERATE', 'Packet Agent', 'Select any eligible opening to generate a grounded, claim-verified application packet.');
        record('08 APPROVE', 'Human Approval Gate', 'Explicit student confirmation is required before applying or recording.');
        record('09 RECORD', 'Tracker Agent', `Discovery complete: ${eligibleCount} eligible roles ready for review.`, {
          opportunities,
          sourceHealth: live.sourceHealth,
          durationMs: Date.now() - started,
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Discovery could not finish.';
        console.error('streamVerificationDiscovery failed:', msg);
        if (!signal.aborted) controller.enqueue(encoder.encode(`data: ${JSON.stringify({ error: msg })}\n\n`));
      } finally {
        try {
          controller.close();
        } catch {
          /* The client disconnected. */
        }
      }
    },
  });
  return new Response(body, {
    headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      'X-Accel-Buffering': 'no',
    },
  });
}

export async function streamPythonGraph(
  pythonUrl: string,
  profile: StudentProfile,
  sources: ListingSource[],
  signal: AbortSignal,
) {
  const ctx = await getWorkspaceContext();
  const payload = buildWorkflowPayload(profile, await mergeListings(sources), ctx.workspaceId);
  const verifiedPackets = (rawPackets: Record<string, Record<string, unknown>>, runId: string, drafts: Record<string, Record<string, unknown>>) => {
    const mapped = buildPacketsMap(rawPackets, runId, drafts);
    for (const [id, packet] of Object.entries(mapped)) {
      const listing = payload.sourceListings.find(item => item.id === id);
      if (listing) mapped[id] = sealPacket(ctx.owner.id, profile, listing, packet);
    }
    return mapped;
  };
  const upstream = await fetch(`${pythonUrl}/api/agent/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...ctx.headers },
    body: JSON.stringify({
      profile: payload.profile,
      preference: payload.preference,
      listings: payload.listings,
      max_packets: payload.max_packets,
      use_feedback_weights: payload.use_feedback_weights,
    }),
    signal: AbortSignal.any([signal, AbortSignal.timeout(35_000)]),
  });

  if (!upstream.ok || !upstream.body) {
    const err = await upstream.json().catch(() => null);
    throw new Error(typeof err?.detail === 'string' ? err.detail : 'Python agent workflow unavailable.');
  }

  const encoder = new TextEncoder();
  let eligibilityMap: Record<string, Record<string, unknown>> = {};
  let riskMap: Record<string, Record<string, unknown>[]> = {};
  let scoresMap: Record<string, Record<string, unknown>> = {};
  let draftsMap: Record<string, Record<string, unknown>> = {};
  let packetsMap: Record<string, Record<string, unknown>> = {};
  let discoveredPythonListings: unknown[] = [];
  let emittedOpportunities = false;
  let lastRunId = '';

  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const reader = upstream.body!.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = '';
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += value;
          const records = buffer.split('\n\n');
          buffer = records.pop() || '';
          for (const rec of records) {
            if (!rec.startsWith('data: ')) continue;
            const raw = JSON.parse(rec.slice(6)) as Record<string, unknown>;
            if (typeof raw.runId === 'string') lastRunId = raw.runId;

            if (raw.type === 'error') {
              controller.enqueue(
                encoder.encode(`data: ${JSON.stringify({ error: raw.message || 'Workflow execution failed.' })}\n\n`),
              );
              continue;
            }

            if (raw.type === 'progress') {
              const node = String(raw.step || 'unknown');
              if (node === 'act' && Array.isArray(raw.listings)) {
                discoveredPythonListings = raw.listings;
              }
              if (node === 'vet') {
                eligibilityMap = (raw.eligibility_map as Record<string, Record<string, unknown>>) || {};
                riskMap = (raw.risk_map as Record<string, Record<string, unknown>[]>) || {};
              }
              if (node === 'rank') {
                scoresMap = (raw.scores_map as Record<string, Record<string, unknown>>) || {};
              }
              if (node === 'generate') {
                draftsMap = (raw.drafts_map as Record<string, Record<string, unknown>>) || {};
                packetsMap = (raw.packets as Record<string, Record<string, unknown>>) || {};
              }
              const portalEvent = createPortalProgressEvent(node, raw);
              controller.enqueue(encoder.encode(`data: ${JSON.stringify(portalEvent)}\n\n`));
              continue;
            }

            if (raw.type === 'approval_required') {
              const review = (raw.review as Record<string, unknown> | undefined) ?? {};
              const rawPackets = (review.packets as Record<string, Record<string, unknown>> | undefined) ?? packetsMap;
              const combinedListings = mergeDiscoveredListings(payload.sourceListings, discoveredPythonListings);
              const opportunities = buildOpportunitiesFromState(
                combinedListings,
                eligibilityMap,
                riskMap,
                scoresMap,
              );
              const packets = verifiedPackets(rawPackets, lastRunId, draftsMap);
              emittedOpportunities = true;
              const portalEvent = createPortalProgressEvent(
                'approval_required',
                { ...raw, runId: lastRunId },
                {
                  opportunities,
                  packets,
                  status: 'awaiting_approval',
                },
              );
              controller.enqueue(encoder.encode(`data: ${JSON.stringify(portalEvent)}\n\n`));
              continue;
            }

            if (raw.type === 'complete' && !emittedOpportunities) {
              const combinedListings = mergeDiscoveredListings(payload.sourceListings, discoveredPythonListings);
              const opportunities = buildOpportunitiesFromState(
                combinedListings,
                eligibilityMap,
                riskMap,
                scoresMap,
              );
              emittedOpportunities = true;
              const portalEvent = createPortalProgressEvent(
                'record',
                { ...raw, runId: lastRunId },
                {
                  opportunities,
                  packets: verifiedPackets(packetsMap, lastRunId, draftsMap),
                  status: 'complete',
                },
              );
              controller.enqueue(encoder.encode(`data: ${JSON.stringify(portalEvent)}\n\n`));
            }
          }
        }
      } catch {
        if (!signal.aborted) {
          controller.enqueue(encoder.encode('data: {"error":"Python workflow stream interrupted."}\n\n'));
        }
      } finally {
        await reader.cancel().catch(() => {});
        try {
          controller.close();
        } catch {
          /* Client closed */
        }
      }
    },
  });

  return new Response(stream, {
    headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      'X-Accel-Buffering': 'no',
    },
  });
}
