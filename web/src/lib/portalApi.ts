import { flushWorkspace } from './workspaceSync';
import { INITIAL_PROFILE, useAppStore } from '../store/useAppStore';
import type { AgentProgressEvent, ListingSource, StudentProfile, TailoredPacket } from '../types';

async function api(path: string, body?: unknown): Promise<Response> {
  const response = await fetch(`/api/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    ...(body instanceof FormData ? { body } : body === undefined ? {} : {
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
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
  const { sources } = await (await api('sources/ingest', source)).json() as { sources: ListingSource[] };
  const store = useAppStore.getState();
  const merged = Array.from(new Map([...store.sources, ...sources].map((item) => [item.id, item])).values());
  if (merged.length > 120) throw new Error('Remove some imported sources before adding more.');
  store.setSources(merged);
  return sources.length;
}

export async function runDiscovery(preview = false) {
  const { profile, sources, setAgentRunning, setActiveAgentStep, addAgentLog, setOpportunities } = useAppStore.getState();
  if (!preview) await flushWorkspace();
  setAgentRunning(true);
  try {
    const response = await api('agent/run', preview ? { profile: INITIAL_PROFILE, sources: [] } : { profile, sources });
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
          setActiveAgentStep(event.step);
          addAgentLog(event);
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

export async function requestPacket(id: string, edits?: Pick<TailoredPacket, 'tailoredBullets' | 'coverLetter'>): Promise<TailoredPacket> {
  await flushWorkspace();
  const { profile, sources } = useAppStore.getState();
  const response = await api(edits ? 'drafts/verify' : 'drafts/generate', {
    opportunityId: id, profile, listing: sources.find((source) => source.id === id), ...edits,
  });
  return response.json();
}

export async function recordDecision(opportunityId: string, status: import('../types').ApplicationStatus, packet?: TailoredPacket) {
  await flushWorkspace();
  const response = await api('tracker/record', { opportunityId, status, confirmed: true, operationKey: crypto.randomUUID(),
    ...(packet ? { packet: { tailoredBullets: packet.tailoredBullets, coverLetter: packet.coverLetter } } : {}),
  });
  const record = await response.json() as import('../types').TrackerItem;
  useAppStore.getState().addTrackerItem(record);
  return record;
}

export async function saveTrackerNotes(opportunityId: string, notes: string) {
  const response = await fetch('/api/tracker/record', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ opportunityId, notes }) });
  if (!response.ok) throw Error('Notes could not be saved.');
  const record = await response.json() as import('../types').TrackerItem;
  useAppStore.getState().addTrackerItem(record);
}
export async function deleteTrackerRecord(opportunityId: string) {
  const response = await fetch('/api/tracker/record', { method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ opportunityId, confirmed: true }) });
  if (!response.ok) throw Error('The tracker record could not be deleted.');
  useAppStore.getState().removeTrackerItem(opportunityId);
}
