'use client';

import { useCallback, useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { ArrowUpRight, Menu, ScanLine } from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { DiscoverView } from './views/DiscoverView';
import { PortalApplyView } from './views/PortalApplyView';
import { PortalProfileView } from './views/PortalProfileView';
import { PortalStudioView } from './views/PortalStudioView';
import { PortalTrackerView } from './views/PortalTrackerView';
import type { InternshipOpportunity } from '../types';
import { WorkspaceStorage } from './WorkspaceStorage';

const publicLinks = [
  ['/#workflow','Workflow'], ['/#discover','Match demo'],
] as const;
const portalLinks = [
  ['/app/profile','Profile'], ['/app/discover','Discover'], ['/app/apply','Apply'], ['/app/tracker','Tracker'],
] as const;

export function Site({children}: {children:ReactNode}) {
  const pathname = usePathname();
  const workspace = pathname.startsWith('/app/');
  const [menuOpen, setMenuOpen] = useState(false);
  const links = workspace ? portalLinks : publicLinks;

  return <>
    <a href="#main" className="skip-link">Skip to content</a>
    <header className={`topbar ${workspace?'topbar-workspace':''}`}>
      <div className="topbar-inner">
        <Link href="/" className="wordmark" onClick={()=>setMenuOpen(false)}><ScanLine aria-hidden="true" size={24}/>InternIQ</Link>
        <button className="nav-toggle" type="button" aria-expanded={menuOpen} aria-controls="site-menu" onClick={()=>setMenuOpen(!menuOpen)}><Menu size={18} aria-hidden="true"/> Menu</button>
        <nav id="site-menu" data-open={menuOpen} aria-label={workspace ? 'Student portal' : 'Project navigation'}>
          {links.map(([href,label])=><Link href={href} key={href} onClick={()=>setMenuOpen(false)}
            aria-current={workspace && (pathname===href || pathname.startsWith(href+'/')) ? 'page' : undefined}>{label}</Link>)}
        </nav>
        {!workspace && <Link href="/app/profile" className="header-cta" onClick={()=>setMenuOpen(false)}>Open portal <ArrowUpRight aria-hidden="true" size={15}/></Link>}
      </div>
    </header>
    <main id="main" className={workspace?'workspace':''} tabIndex={-1}>
      {workspace ? <Workspace pathname={pathname}/> : children}
    </main>
  </>;
}

function Workspace({pathname}: {pathname:string}) {
  const [, , view, requestedId] = pathname.split('/');
  const [hydrated, setHydrated] = useState(false);
  const [catalogError, setCatalogError] = useState(false);
  const { opportunities, setOpportunities, selectedOpportunity, selectOpportunity, editorOpen, setEditorOpen } = useAppStore();

  const onStorageReady = useCallback(() => setHydrated(true), []);

  useEffect(()=>{
    if(!hydrated || opportunities.length) return;
    const controller = new AbortController();
    fetch('/api/opportunities',{signal:controller.signal})
      .then(async response=>{
        if(!response.ok) throw Error('Catalog unavailable');
        return await response.json() as InternshipOpportunity[];
      })
      .then(items=>{
        if(!controller.signal.aborted && !useAppStore.getState().opportunities.length) setOpportunities(items);
      })
      .catch(()=>{if(!controller.signal.aborted) setCatalogError(true);});
    return ()=>controller.abort();
  },[hydrated, opportunities.length, setOpportunities]);

  useEffect(()=>{
    const matching = requestedId && opportunities.find(item=>encodeURIComponent(item.id)===requestedId);
    if(matching && matching.id!==selectedOpportunity.id) selectOpportunity(matching);
  },[requestedId, opportunities, selectedOpportunity.id, selectOpportunity]);

  const hasListing = opportunities.some(item => item.id===selectedOpportunity.id && (!requestedId || encodeURIComponent(item.id)===requestedId));
  return <>
    <WorkspaceStorage onReady={onStorageReady}/>
    {!hydrated ? <p role="status">Opening student workspace…</p> : <>
      {view==='profile' && <PortalProfileView/>}
      {view==='discover' && <DiscoverView portal/>}
      {view==='tracker' && <PortalTrackerView/>}
      {(view==='apply' || view==='studio') && (hasListing
        ? (view==='apply' ? <PortalApplyView key={selectedOpportunity.id}/> : <PortalStudioView key={selectedOpportunity.id}/>)
        : <div className="scene-copy"><h1>Application packet</h1><p role="status">{opportunities.length || catalogError ? 'This listing is unavailable in your workspace.' : 'Loading the opportunity…'}</p><Link href="/app/discover" className="pill">Browse internships</Link></div>)}
    </>}
    {catalogError && !opportunities.length && <p className="upload-error" role="alert">The catalog could not load. Refresh the page to retry.</p>}
    {editorOpen && <PortalStudioView key={selectedOpportunity.id} modal onClose={()=>setEditorOpen(false)}/>}
  </>;
}
