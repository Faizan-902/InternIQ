import { flushWorkspace } from './workspaceSync';
import { INITIAL_PROFILE, useAppStore } from '../store/useAppStore';
import type { AgentProgressEvent, ApplicationStatus, ListingSource, StudentProfile, TailoredPacket, TrackerItem } from '../types';

async function api(path: string, body?: unknown): Promise<Response> {
  const response = await fetch(`/api/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    ...(body instanceof FormData
      ? { body }
      : body === undefined
        ? {}
        : {
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === 'string' ? error.detail : 'InternIQ could not complete the request.');
  }
  return response;
}

export async function uploadResume(file?: File): Promise<StudentProfile> {
  if (!file) return (await api('profile/sample', {})).json();
  const body = new FormData();
  body.set('file', file);
  return (await api('profile/upload', body)).json();
}

export async function addSource(source: { url?: string; csv_text?: string; description?: string }) {
  const { sources } = (await (await api('sources/ingest', source)).json()) as { sources: ListingSource[] };
  const store = useAppStore.getState();
  const merged = Array.from(new Map([...store.sources, ...sources].map((item) => [item.id, item])).values());
  if (merged.length > 120) throw new Error('Remove some imported sources before adding more.');
  store.setSources(merged);
  return sources.length;
}

export async function runDiscovery(preview = false) {
  const {
    profile,
    sources,
    setAgentRunning,
    setActiveAgentStep,
    setActiveRunId,
    addAgentLog,
    setOpportunities,
    updatePacket,
  } = useAppStore.getState();
  if (!preview) await flushWorkspace();
  setAgentRunning(true);
  if (!preview) setActiveRunId(null);

  try {
    const response = await api(
      'agent/run',
      preview ? { profile: INITIAL_PROFILE, sources: [] } : { profile, sources },
    );
    if (!response.body) throw new Error('Discovery did not return a stream.');
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = '';
    let completed = false;
    try {
      while (true) {
        const item = await reader.read();
        if (item.done) break;
        pending += item.value;
        const records = pending.split('\n\n');
        pending = records.pop() || '';
        for (const record of records) {
          if (!record.startsWith('data: ')) continue;
          const event = JSON.parse(record.slice(6)) as AgentProgressEvent;
          if (event.error) throw new Error(event.error);
          if (!preview && event.runId) setActiveRunId(event.runId);
          setActiveAgentStep(event.step);
          addAgentLog(event);
          if (!preview && event.packets) {
            for (const pkt of Object.values(event.packets)) {
              updatePacket(pkt);
            }
          }
          if (event.opportunities) {
            if (!preview) setOpportunities(event.opportunities);
            completed = true;
          }
        }
      }
    } finally {
      await reader.cancel().catch(() => {});
    }
    if (!completed) throw new Error('Discovery ended before results were ready.');
  } finally {
    setAgentRunning(false);
  }
}

export async function requestPacket(
  id: string,
  edits?: Pick<TailoredPacket, 'tailoredBullets' | 'coverLetter'>,
): Promise<TailoredPacket> {
  await flushWorkspace();
  const { profile, sources, packets, activeRunId } = useAppStore.getState();
  const existing = packets[id];
  const runId = existing?.runId || activeRunId;

  if (edits && runId) {
    try {
      const response = await api(`agent/runs/${encodeURIComponent(runId)}/edit`, {
        opportunityId: id,
        tailoredBullets: edits.tailoredBullets,
        coverLetter: edits.coverLetter,
        profile,
      });
      const edited = (await response.json()) as {
        opportunityId: string;
        version: number;
        tailoredBullets: string[];
        coverLetter: string;
        profileFactsVerified: boolean;
        approved: boolean;
        audit?: string[];
      };
      return {
        opportunityId: edited.opportunityId,
        tailoredBullets: edited.tailoredBullets,
        coverLetter: edited.coverLetter,
        profileFactsVerified: edited.profileFactsVerified,
        approved: false,
        version: edited.version,
        runId,
        audit: edited.audit,
      };
    } catch (err) {
      const msg = (err as Error).message || '';
      if (!msg.includes('Python backend URL is required')) {
        throw err;
      }
    }
  }

  const response = await api(edits ? 'drafts/verify' : 'drafts/generate', {
    opportunityId: id,
    profile,
    listing: sources.find((source) => source.id === id),
    ...edits,
  });
  const packet = (await response.json()) as TailoredPacket;
  return {
    ...packet,
    version: edits ? (existing?.version ?? 1) + 1 : (existing?.version ?? 1),
    ...(runId ? { runId } : {}),
  };
}

export async function submitRunDecision(params: {
  runId: string;
  opportunityId: string;
  decision: 'approve' | 'reject';
  action: 'save_draft' | 'update_tracker';
  packetVersion?: number;
}): Promise<{ runId: string; status: string; recordedEventId: string | null }> {
  await flushWorkspace();
  const { profile, setActiveRunId } = useAppStore.getState();
  const response = await api(`agent/runs/${encodeURIComponent(params.runId)}/resume`, {
    opportunityId: params.opportunityId,
    userDecision: params.decision,
    action: params.action,
    packetVersion: params.packetVersion,
    profile,
  });
  const result = (await response.json()) as {
    runId: string;
    status: string;
    recordedEventId: string | null;
  };
  if (result.status === 'recorded' || result.status === 'review_closed') {
    setActiveRunId(null);
  }
  return result;
}

export async function recordDecision(opportunityId: string, status: ApplicationStatus, packet?: TailoredPacket) {
  await flushWorkspace();
  const response = await api('tracker/record', {
    opportunityId,
    status,
    confirmed: true,
    operationKey: crypto.randomUUID(),
    ...(packet ? { packet: { tailoredBullets: packet.tailoredBullets, coverLetter: packet.coverLetter } } : {}),
  });
  const record = (await response.json()) as TrackerItem;
  useAppStore.getState().addTrackerItem(record);
  return record;
}

export async function saveTrackerNotes(opportunityId: string, notes: string) {
  const response = await fetch('/api/tracker/record', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ opportunityId, notes }),
  });
  if (!response.ok) throw Error('Notes could not be saved.');
  const record = (await response.json()) as TrackerItem;
  useAppStore.getState().addTrackerItem(record);
}

export async function deleteTrackerRecord(opportunityId: string) {
  const response = await fetch('/api/tracker/record', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ opportunityId, confirmed: true }),
  });
  if (!response.ok) throw Error('The tracker record could not be deleted.');
  useAppStore.getState().removeTrackerItem(opportunityId);
}
