'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useAppStore } from '../../store/useAppStore';
import { DiscoverPage } from '../discovery/DiscoverPage';
import { ApplyPage } from '../applications/ApplyPage';
import { ProfilePage } from '../profile/ProfilePage';
import { PacketEditor } from '../packets/PacketEditor';
import { TrackerPage } from '../tracker/TrackerPage';
import type { InternshipOpportunity } from '../../types';
import { WorkspaceStorage } from './WorkspaceStorage';

export function StudentWorkspace({ pathname }: { pathname: string }) {
  const [, , view, requestedId] = pathname.split('/');
  const [hydrated, setHydrated] = useState(false);
  const [catalogError, setCatalogError] = useState(false);
  const {
    opportunities,
    setOpportunities,
    selectedOpportunity,
    selectOpportunity,
    editorOpen,
    setEditorOpen,
  } = useAppStore();

  const onStorageReady = useCallback(() => setHydrated(true), []);

  useEffect(() => {
    if (!hydrated || opportunities.length) return;
    const controller = new AbortController();
    fetch('/api/opportunities', { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw Error('Catalog unavailable');
        return (await response.json()) as InternshipOpportunity[];
      })
      .then((items) => {
        if (!controller.signal.aborted && !useAppStore.getState().opportunities.length) {
          setOpportunities(items);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setCatalogError(true);
      });
    return () => controller.abort();
  }, [hydrated, opportunities.length, setOpportunities]);

  useEffect(() => {
    if (!opportunities.length) return;
    const matching = requestedId
      ? opportunities.find((item) => encodeURIComponent(item.id) === requestedId)
      : opportunities.find((item) => item.id === selectedOpportunity.id) ?? opportunities[0];
    if (matching && matching.id !== selectedOpportunity.id) selectOpportunity(matching);
  }, [requestedId, opportunities, selectedOpportunity.id, selectOpportunity]);

  const hasListing = opportunities.some(
    (item) => item.id === selectedOpportunity.id && (!requestedId || encodeURIComponent(item.id) === requestedId),
  );

  return (
    <>
      <WorkspaceStorage onReady={onStorageReady} />
      {!hydrated ? (
        <p role="status">Opening student workspace…</p>
      ) : (
        <>
          {view === 'profile' && <ProfilePage />}
          {view === 'discover' && <DiscoverPage portal />}
          {view === 'tracker' && <TrackerPage />}
          {(view === 'apply' || view === 'studio') &&
            (hasListing ? (
              view === 'apply' ? (
                <ApplyPage key={selectedOpportunity.id} />
              ) : (
                <PacketEditor key={selectedOpportunity.id} />
              )
            ) : (
              <div className="scene-copy">
                <h1>Application packet</h1>
                <p role="status">
                  {opportunities.length || catalogError
                    ? 'This listing is unavailable in your workspace.'
                    : 'Loading the opportunity…'}
                </p>
                <Link href="/app/discover" className="pill">
                  Browse internships
                </Link>
              </div>
            ))}
        </>
      )}
      {catalogError && !opportunities.length && (
        <p className="upload-error" role="alert">
          The catalog could not load. Refresh the page to retry.
        </p>
      )}
      {editorOpen && <PacketEditor key={selectedOpportunity.id} modal onClose={() => setEditorOpen(false)} />}
    </>
  );
}
