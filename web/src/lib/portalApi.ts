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
  const { profile, sources } = useAppStore.getState();
  const response = await api(edits ? 'drafts/verify' : 'drafts/generate', {
    opportunityId: id, profile, listing: sources.find((source) => source.id === id), ...edits,
  });
  return response.json();
}
