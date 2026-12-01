'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, ArrowUpRight, FileCheck2, ScanLine, Search, ShieldAlert } from 'lucide-react';
import type { InternshipOpportunity } from '../types';

import { Passage } from './Passage';

const stages = [
  { title:'Discover', icon:Search, description:'Start with your résumé and preferences. InternIQ organizes live openings so you can compare roles in one place.' },
  { title:'Verify', icon:ScanLine, description:'Inspect eligibility checks, listing warnings, and the skills or experience behind each match.' },
  { title:'Prepare', icon:FileCheck2, description:'Review a résumé and cover letter draft grounded in your profile, then apply on the employer’s site.' },
];

export function Landing() {
  const [roles, setRoles] = useState<InternshipOpportunity[]>([]);
  const [selected, setSelected] = useState<InternshipOpportunity | null>(null);
  const [stageIndex, setStage] = useState(0);
  const stage = stages[stageIndex];
  const StageIcon = stage.icon;

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/opportunities', { signal: controller.signal })
      .then(async (res) => (res.ok ? ((await res.json()) as InternshipOpportunity[]) : []))
      .then((items) => {
        if (controller.signal.aborted || !items.length) return;
        const slice = items.slice(0, 4);
        setRoles(slice);
        setSelected(slice[0]);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  return <>
    <section className="passage-track" aria-label="InternIQ introduction">
      <div className="passage-stage">
        <Passage/>
        <div className="passage-label"><span>Team HumanBot / InternIQ</span><span>Bengaluru · India</span></div>
        <h1 className="passage-title"><span>Find the role.</span><span>Know the fit.</span></h1>
        <div className="passage-story" aria-label="Application workflow">
          <p><small>01 / Discover</small>Collect the opportunities.</p>
          <p><small>02 / Verify</small>Check every requirement.</p>
          <p><small>03 / Rank</small>See what drives the match.</p>
          <p><small>04 / Prepare</small>Review it. Then apply.</p>
        </div>
        <div className="passage-bottom">
          <p>Discover internships, check the evidence behind every match, and prepare your application with InternIQ.</p>
          <a className="dive-link" href="#workflow">Explore the workflow ↓</a>
          <Link className="header-cta" href="/app/profile">Open student portal <ArrowUpRight size={17}/></Link>
        </div>
      </div>
    </section>

    <section id="workflow" className="chapter shell">
      <header className="chapter-heading">
        <p className="eyebrow">How InternIQ works</p>
        <h2>From search to application.</h2>
      </header>
      <div className="workflow">
        <div className="workflow-options" aria-label="Workflow stages">
          {stages.map(({title,icon:Icon},index)=><button type="button" key={title} aria-pressed={stageIndex===index} onClick={()=>setStage(index)}>
            <Icon aria-hidden="true" size={20}/>{title}<ArrowRight className="stage-arrow" aria-hidden="true" size={18}/>
          </button>)}
        </div>
        <div className="workflow-panel" aria-live="polite">
          <StageIcon aria-hidden="true" size={38} strokeWidth={1.3}/><h3>{stage.title}</h3><p>{stage.description}</p>
          <Link href={stageIndex===0?'/app/profile':stageIndex===1?'#discover':'/app/discover'} className="inline-link">
            {stageIndex===0?'Build a profile':stageIndex===1?'Inspect an example':'Browse roles'} <ArrowUpRight size={16} aria-hidden="true"/>
          </Link>
        </div>
      </div>
    </section>

    <section id="discover" className="demo-section">
      <div className="chapter shell">
        <header className="chapter-heading">
          <p className="eyebrow">Interactive demo</p>
          <h2>See what drives a match.</h2>
          <p>Choose a sample listing to inspect the score or see why a listing was flagged.</p>
        </header>
        <div className="demo-grid">
          <div className="demo-list" aria-label="Live internships">
            {roles.length ? roles.map((role) => (
              <button key={role.id} type="button" aria-pressed={role.id === selected?.id} onMouseEnter={() => setSelected(role)} onFocus={() => setSelected(role)} onClick={() => setSelected(role)}>
                <span><strong>{role.company}</strong><small>{role.role}</small></span>
                <span>{role.scamSignal ? 'Flagged' : role.scoreAvailable === false ? 'Live' : `${role.matchScore}%`} <ArrowRight size={16} aria-hidden="true"/></span>
              </button>
            )) : <p className="listing-empty">Loading live internship openings…</p>}
          </div>
          <article className="demo-detail" aria-live="polite">
            {selected?.scamSignal ? (
              <div className="demo-detail-panel" aria-hidden={false}>
                <ShieldAlert aria-hidden="true" size={28}/><h3>Listing flagged</h3><p>{selected.scamReason}</p>
              </div>
            ) : selected ? (
              <div className="demo-detail-panel" aria-hidden={false}>
                <p className="eyebrow">{selected.company} · {selected.location}</p>
                <h3>{selected.scoreAvailable === false ? 'Live' : <>{selected.matchScore}<small>%</small></>}</h3>
                <div className="demo-factors">
                  {([
                    ['Skills', selected.breakdown.technical], ['Experience', selected.breakdown.experience], ['Location', selected.breakdown.location],
                  ] as const).map(([name, value]) => <div key={name}><span>{name}<b>{value === null ? 'Unavailable' : `${value}%`}</b></span><meter aria-label={name} min={0} max={100} value={value ?? 0}/></div>)}
                </div>
              </div>
            ) : (
              <div className="demo-detail-panel" aria-hidden={false}>
                <p className="eyebrow">Live Greenhouse feed</p><p>Open the student portal to rank live openings against your résumé.</p>
              </div>
            )}
          </article>
        </div>
      </div>
    </section>

      <div className="team-links shell">
        <a className="inline-link" href="https://drive.google.com/file/d/1b8iiqrVuOP8fNKI_3BSNIOYNiOMFvNoL/view?usp=sharing" target="_blank" rel="noreferrer">Project report <ArrowUpRight size={16} aria-hidden="true"/></a>
        <a className="inline-link" href="https://github.com/Faizan-902/InternIQ" target="_blank" rel="noreferrer">Source repository <ArrowUpRight size={16} aria-hidden="true"/></a>
      </div>
    <footer className="landing-footer"><div className="shell"><strong>InternIQ</strong><span>Team HumanBot · Bengaluru</span><Link href="/app/profile">Student portal <ArrowUpRight size={15} aria-hidden="true"/></Link></div></footer>
  </>;
}
