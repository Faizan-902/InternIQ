'use client';

import { useEffect, useRef, useState } from 'react';
import { installWorkspaceFlush } from '../../lib/workspaceSync';
import { useAppStore, workspaceSnapshot } from '../../store/useAppStore';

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
      if (stored.snapshot) useAppStore.setState({ ...stored.snapshot, opportunities: [] });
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
      window.location.assign('/');
    } catch (error) { setStatus((error as Error).message); setFailed(true); setDeleting(false); }
  }

  return <aside className="workspace-storage" aria-label="Workspace storage">
    <p role={failed ? 'alert' : 'status'}>{status}</p>
    {failed && (conflict
      ? <button className="text-action" onClick={() => window.location.reload()}>Reload saved workspace (discards unsaved edits)</button>
      : <button className="text-action" onClick={() => retry.current()}>Retry storage connection</button>)}
    <details className="workspace-privacy">
      <summary>Privacy &amp; data</summary>
      <small>Your workspace is available in this browser for 30 days. Clearing browser data removes access. Original résumé files are not retained. Downloaded documents stay on your device.</small>
      <button className="text-action" onClick={() => {
        void fetch('/api/workspace').then(async response => {
          if (!response.ok) throw Error('Export unavailable. Retry.');
          const url = URL.createObjectURL(await response.blob());
          const link = document.createElement('a'); link.href = url; link.download = 'InternIQ_Workspace.json'; link.click(); URL.revokeObjectURL(url);
        }).catch(error => { setStatus((error as Error).message); setFailed(true); });
      }}>Export workspace</button>
      <button className="text-action" onClick={() => setConfirmDelete(value => !value)} disabled={deleting}>Clear workspace</button>
      {confirmDelete && <div><p>Delete your saved profile, drafts, imported listings and tracker? Service backups follow the storage provider’s retention policy.</p>
      <button className="text-action" disabled={deleting} onClick={() => void erase()}>{deleting ? 'Deleting…' : 'Delete workspace permanently'}</button>
      <button className="text-action" disabled={deleting} onClick={() => setConfirmDelete(false)}>Cancel</button>
      </div>}
    </details>
  </aside>;
}
