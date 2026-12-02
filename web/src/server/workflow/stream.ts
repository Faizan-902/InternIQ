import { fetchLiveDiscovery } from '../catalog';
import { importSources } from '../portal';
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
        const live = await fetchLiveDiscovery({ profile, signal });
        const listings = Array.from(
          new Map([...sources.filter((s) => s.source !== 'catalog'), ...live.listings].map((s) => [s.canonicalUrl || s.url || s.id, s])).values(),
        );
        record('03 ACT', 'Public feed preview', `Retrieved ${listings.length} feed/import records. This preview does not run the AI planner or approval workflow.`, {
          retrievedCount: listings.length, sourceHealth: live.sourceHealth,
        });
        const opportunities = await rankAuthoritative(profile, listings);
        record('06 RANK', 'Python verification preview', `Checked and scored ${opportunities.length} records. Employer legitimacy and continued availability are not guaranteed.`, {
          opportunities, sourceHealth: live.sourceHealth, durationMs: Date.now() - started, status: 'preview_complete',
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
  reconnectRunId?: string,
  operation: 'discover' | 'prepare_packet' = 'discover',
) {
  const ctx = await getWorkspaceContext();
  const payload = buildWorkflowPayload(profile, sources.filter(source => source.source !== 'catalog'), ctx.workspaceId);
  const verifiedPackets = (rawPackets: Record<string, Record<string, unknown>>, runId: string, drafts: Record<string, Record<string, unknown>>) => {
    const mapped = buildPacketsMap(rawPackets, runId, drafts);
    for (const [id, packet] of Object.entries(mapped)) {
      const listing = mergeDiscoveredListings(payload.sourceListings, discoveredPythonListings).find(item => item.id === id);
      if (listing) mapped[id] = sealPacket(ctx.owner.id, profile, listing, packet);
    }
    return mapped;
  };
  if (reconnectRunId) {
    const statusResponse = await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(reconnectRunId)}`, {
      headers: ctx.headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(10000),
    });
    const status = await statusResponse.json();
    if (!statusResponse.ok || status.profileId !== payload.profile.profile_id) throw Error('This run is unavailable or belongs to an earlier profile revision.');
  }
  const upstream = reconnectRunId ? await fetch(`${pythonUrl}/api/agent/runs/${encodeURIComponent(reconnectRunId)}/events`, {
    headers: ctx.headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.any([signal, AbortSignal.timeout(150000)]),
  }) : await fetch(`${pythonUrl}/api/agent/run`, {
    method: 'POST', cache: 'no-store', redirect: 'error',
    headers: { 'Content-Type': 'application/json', ...ctx.headers },
    body: JSON.stringify({
      operation,
      profile: payload.profile,
      preference: payload.preference,
      listings: payload.listings,
      max_packets: operation === 'prepare_packet' ? 1 : payload.max_packets,
      use_feedback_weights: payload.use_feedback_weights,
    }),
    signal: AbortSignal.any([signal, AbortSignal.timeout(150_000)]),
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
  let rankedListingIds: string[] = [];
  let discoveredPythonListings: unknown[] = [];
  let emittedOpportunities = false;
  let lastRunId = reconnectRunId || upstream.headers.get('x-interniq-run-id') || '';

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
            const dataLine = rec.split('\n').find(line => line.startsWith('data: '));
            if (!dataLine) continue;
            const raw = JSON.parse(dataLine.slice(6)) as Record<string, unknown>;
            if (typeof raw.runId === 'string') lastRunId = raw.runId;

            if (raw.type === 'queued' || raw.type === 'worker_started') {
              controller.enqueue(encoder.encode(`data: ${JSON.stringify(createPortalProgressEvent(String(raw.type), { ...raw, runId: lastRunId }))}\n\n`));
              continue;
            }
            if (raw.type === 'error') {
              controller.enqueue(
                encoder.encode(`data: ${JSON.stringify({ error: raw.message || 'Workflow execution failed.', runId: lastRunId })}\n\n`),
              );
              continue;
            }

            if (raw.type === 'progress') {
              const node = String(raw.step || 'unknown');
              if (typeof raw.completion_status === 'string' && raw.completion_status.startsWith('failed_')) {
                controller.enqueue(encoder.encode(`data: ${JSON.stringify({ error: 'AI workflow stopped before completion. Check model and source configuration.', runId: lastRunId })}\n\n`));
                continue;
              }
              if (node === 'act' && Array.isArray(raw.listings)) {
                discoveredPythonListings = raw.listings;
              }
              if (raw.eligibility_map) {
                eligibilityMap = (raw.eligibility_map as Record<string, Record<string, unknown>>) || {};
              }
              if (raw.risk_map) {
                riskMap = (raw.risk_map as Record<string, Record<string, unknown>[]>) || {};
              }
              if (node === 'rank') {
                scoresMap = (raw.scores_map as Record<string, Record<string, unknown>>) || {};
                rankedListingIds = Array.isArray(raw.ranked_listing_ids) ? raw.ranked_listing_ids.filter((id): id is string => typeof id === 'string') : [];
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
                rankedListingIds,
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
                rankedListingIds,
              );
              emittedOpportunities = true;
              const portalEvent = createPortalProgressEvent(
                'complete',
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
          controller.enqueue(encoder.encode(`data: ${JSON.stringify({error: 'Workflow stream interrupted. Reconnect to the existing run; execution is retained.', runId: lastRunId})}\n\n`));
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
