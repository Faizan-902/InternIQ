'use client';

import { useEffect, useRef, useState } from 'react';
import { installWorkspaceFlush, flushWorkspace } from '../../lib/workspaceSync';
import { triggerTextDownload } from '../../lib/downloadResume';
import { buildWorkspaceExport } from '../../lib/reminders';
import { EMPTY_OPPORTUNITY, INITIAL_PROFILE, useAppStore, workspaceSnapshot, restoreWorkspaceSnapshot } from '../../store/useAppStore';

type StoredWorkspace = { snapshot: ReturnType<typeof workspaceSnapshot> | null; revision: number };
async function checked(response: Response) {
  const body = await response.json();
  if (!response.ok) throw Object.assign(Error(body.detail || 'Workspace storage is unavailable.'), { status: response.status });
  return body as StoredWorkspace;
}
let opening: Promise<StoredWorkspace> | undefined;
function openWorkspace() {
  return opening ??= fetch('/api/workspace', { method: 'POST' }).then(checked).finally(() => { opening = undefined; });
}

export function WorkspaceStorage({ onReady }: { onReady: () => void }) {
  const [status, setStatus] = useState('Opening workspace…');
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const retry = useRef<() => void>(() => {});
  const [conflict, setConflict] = useState(false);

  useEffect(() => {
    let disposed = false;
    let unsubscribe: (() => void) | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let revision = 0;
    let writing = false;
    let pending: string | null = null;
    let last = '';
    let stopped = false;
    const waiters: { resolve: () => void; reject: (error: Error) => void }[] = [];

    async function save() {
      if (writing || disposed || stopped || !pending) return;
      writing = true;
      const body = pending;
      pending = null;
      setStatus('Saving workspace…');
      try {
        const saved = await checked(await fetch('/api/workspace', {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ revision, snapshot: JSON.parse(body) }),
        }));
        revision = saved.revision;
        if (!disposed) { setStatus('All changes saved'); setFailed(false); }
      } catch (error) {
        stopped = true;
        for (const waiter of waiters.splice(0)) waiter.reject(error as Error);
        pending ??= body;
        const code = (error as Error & { status?: number }).status;
        if (code === 409 || code === 401) setConflict(true);
        else retry.current = () => { stopped = false; void save(); };
        if (!disposed) { setStatus((error as Error).message); setFailed(true); }
      } finally {
        writing = false;
        if (pending && !disposed && !stopped) void save();
        else if (!stopped) for (const waiter of waiters.splice(0)) waiter.resolve();
      }
    }

    retry.current = () => setAttempt(value => value + 1);
    void openWorkspace().then(stored => {
      if (disposed) return;
      revision = stored.revision;
      if (stored.snapshot) restoreWorkspaceSnapshot(stored.snapshot);
      // Remove legacy browser copies; existing data is never silently uploaded.
      localStorage.removeItem('interniq-student-v2');
      last = JSON.stringify(workspaceSnapshot());
      setStatus('Workspace ready');
      setFailed(false);
      unsubscribe = useAppStore.subscribe(state => {
        const next = JSON.stringify(workspaceSnapshot(state));
        if (next === last) return;
        last = next;
        pending = next;
        setStatus('Unsaved changes…');
        clearTimeout(timer);
        timer = setTimeout(() => { void save(); }, 250);
      });
      installWorkspaceFlush(() => {
        if (stopped) return Promise.reject(Error('Reconnect workspace storage before continuing.'));
        if (!pending && !writing) return Promise.resolve();
        return new Promise<void>((resolve, reject) => {
          waiters.push({ resolve, reject });
          clearTimeout(timer);
          void save();
        });
      });
      onReady();
    }).catch(error => {
      if (!disposed) { setStatus((error as Error).message); setFailed(true); }
    });
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (pending || writing || stopped) { event.preventDefault(); }
    };
    window.addEventListener('beforeunload', beforeUnload);
    return () => {
      disposed = true;
      installWorkspaceFlush();
      for (const waiter of waiters.splice(0)) waiter.reject(Error('Workspace closed.'));
      unsubscribe?.();
      clearTimeout(timer);
      window.removeEventListener('beforeunload', beforeUnload);
    };
  }, [attempt, onReady]);

  async function erase() {
    setDeleting(true);
    try {
      const response = await fetch('/api/workspace', { method: 'DELETE' });
      if (!response.ok) throw Error('Deletion failed. Retry.');
      localStorage.removeItem('interniq-student-v2');
      useAppStore.setState({
        profile: INITIAL_PROFILE,
        sources: [],
        packets: {},
        trackerItems: [],
        opportunities: [],
        selectedOpportunity: EMPTY_OPPORTUNITY,
        agentLog: [],
      });
      window.location.assign('/');
    } catch (error) { setStatus((error as Error).message); setFailed(true); setDeleting(false); }
  }

  async function exportWorkspace() {
    try {
      await flushWorkspace();
      const response = await fetch('/api/workspace');
      if (!response.ok) throw Error('Saved workspace export is unavailable. Retry.');
      const body = await response.json() as StoredWorkspace;
      const backend = await fetch('/api/backend/export');
      if (!backend.ok) throw Error('Backend export is unavailable. Retry to include practice sessions and saved answers.');
      const payload = { ...buildWorkspaceExport(body.snapshot ?? workspaceSnapshot()), backend: await backend.json() };
      triggerTextDownload('interniq-workspace-export.json', JSON.stringify(payload, null, 2), 'application/json');
    } catch (error) {
      setStatus((error as Error).message || 'Export unavailable. Retry.');
      setFailed(true);
    }
  }

  return <aside className="workspace-storage" aria-label="Workspace storage">
    <p role={failed ? 'alert' : 'status'}>{status}</p>
    {failed && (conflict
      ? <button className="text-action" onClick={() => window.location.reload()}>Reload saved workspace (discards unsaved edits)</button>
      : <button className="text-action" onClick={() => retry.current()}>Retry storage connection</button>)}
    <details className="workspace-privacy">
      <summary>Privacy &amp; data</summary>
      <small>Your private workspace (profile, preferences, imported sources, packets, approvals, tracker, and interview practice) is stored for 30 days. Original résumé files are not retained. After deletion, minimal closure and revocation identifiers remain to block late writes; they do not contain your profile or application content. Downloaded files (PDFs, JSON/Markdown exports, .ics reminders) remain on your device, and provider-managed database backups follow Neon’s retention policy.</small>
      <button className="text-action" type="button" onClick={() => void exportWorkspace()}>Export workspace (.json)</button>
      <button className="text-action" onClick={() => setConfirmDelete(value => !value)} disabled={deleting}>Clear workspace</button>
      {confirmDelete && <div><p>Delete your saved workspace snapshot, server approvals, tracker events, and session cookie? Downloaded device copies and provider backups follow device/provider retention.</p>
      <button className="text-action" disabled={deleting} onClick={() => void erase()}>{deleting ? 'Deleting…' : 'Delete workspace data'}</button>
      <button className="text-action" disabled={deleting} onClick={() => setConfirmDelete(false)}>Cancel</button>
      </div>}
    </details>
  </aside>;
}
