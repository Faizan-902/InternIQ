import { api } from './http';
import { useAppStore } from '../../store/useAppStore';
import type { ListingSource, StudentProfile } from '../../types';
import { flushWorkspace } from '../workspaceSync';

export async function uploadResume(file?: File, hostedProcessingConsent = false): Promise<StudentProfile> {
  if (!file) return (await api('profile/sample', {})).json();
  await flushWorkspace();
  const body = new FormData();
  body.set('file', file);
  body.set('hosted_processing_consent', String(hostedProcessingConsent));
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
