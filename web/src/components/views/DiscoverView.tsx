import { useEffect, useState } from 'react';
import { ArrowUpRight, Search } from 'lucide-react';
import { INITIAL_OPPORTUNITIES, useAppStore } from '../../store/useAppStore';

const filters = [
  ['all', 'All sources'], ['eligible', 'Eligible only'], ['location', 'Remote / Bengaluru'], ['scam', 'Scam flagged'],
] as const;

export function DiscoverView({ portal = false }: { portal?: boolean }) {
  const { opportunities, selectedOpportunity, selectOpportunity, setPreviewOpportunity, setEditorOpen, setView, showcaseOpportunity, setShowcaseOpportunity } = useAppStore();
  const [filter, setFilter] = useState<(typeof filters)[number][0] | null>(null);
  const [query, setQuery] = useState('');
  const [showSearch, setShowSearch] = useState(portal);
  const selected = portal ? selectedOpportunity : showcaseOpportunity;
  const collection = portal ? opportunities : INITIAL_OPPORTUNITIES.slice(0, 4);
  const searchTerm = query.trim().toLowerCase();
  const filtered = collection.filter((item) => {
    if (searchTerm && !`${item.company} ${item.role} ${item.location}`.toLowerCase().includes(searchTerm)) return false;
    if (filter === 'eligible') return item.eligible === 'ELIGIBLE' && !item.scamSignal;
    if (filter === 'location') return /bengaluru|bangalore|remote/i.test(item.location);
    if (filter === 'scam') return item.scamSignal;
    return true;
  });

  // Filtering can hide a selected listing. Only display details and actions for visible results.
  const details = filtered.find(item => item.id === selected.id) ?? filtered[0];
  useEffect(() => {
    if (details && details.id !== selected.id) {
      if (portal) selectOpportunity(details);
      else setShowcaseOpportunity(details);
    }
  }, [details, portal, selectOpportunity, selected.id, setShowcaseOpportunity]);

  const canPrepare = portal && details && !details.scamSignal;

  return (
    <div className="scene-copy scene-copy--discover">
      <div className="scene-index">{portal ? 'Your results' : 'Sample internship matches'}</div>
      {portal ? <h1>Discover internships</h1> : <h2>Find your <em>fit.</em></h2>}
      <div className="discovery-filter" aria-label="Listing filters">
        <button className="search-toggle" type="button" aria-label="Search listings" aria-expanded={showSearch} onClick={() => {
          setShowSearch(!showSearch); if (showSearch) setQuery('');
        }}><Search aria-hidden="true" /></button>
        {filters.slice(0, portal ? 4 : 3).map(([value, label]) => (
          <button key={value} type="button" aria-pressed={(filter ?? 'all') === value}
            className={value === (filter ?? 'all') ? 'filter-highlight' : undefined} onClick={() => { setPreviewOpportunity(null); setFilter(value); }}>
            {label}
          </button>
        ))}
      </div>
      {showSearch && <input className="discovery-search" aria-label="Search company, role or location"
        placeholder="Search company, role or location" value={query} onChange={(event) => { setPreviewOpportunity(null); setQuery(event.target.value); }} />}
      <div className="discovery-list" aria-label="Internship listings" onMouseLeave={() => setPreviewOpportunity(null)}>
        {filtered.map((item) => (
          <button key={item.id} type="button" className="discovery-row" aria-pressed={item.id === details?.id}
            data-flagged={item.scamSignal} onPointerEnter={() => setPreviewOpportunity(item)} onFocus={() => setPreviewOpportunity(item)}
            onBlur={() => setPreviewOpportunity(null)} onClick={() => {
              if (portal) {
                selectOpportunity(item);
                setPreviewOpportunity(null);
              }
              else {
                setShowcaseOpportunity(item);
                setPreviewOpportunity(item);
              }
            }}>
            <span className="listing-name">{item.company}{!item.scamSignal && ` · ${item.role}`}</span>
            {item.scamSignal ? <span className="listing-flag">Scam signal flagged</span> : <>
              <span className="listing-status" data-eligible={item.eligible === 'ELIGIBLE'}>{item.eligible}</span>
              <span className="listing-score">{item.matchScore}% match</span>
            </>}
          </button>
        ))}
        {!filtered.length && <p className="listing-empty">{collection.length ? 'No listings match this filter.' : 'Open Profile and run discovery to see your matches.'}</p>}
      </div>
      <p className="result-count" role="status">{filtered.length} {filtered.length === 1 ? 'result' : 'results'}</p>
      {details && <section className="match-details" aria-label="Selected internship details">
        <div className="match-details-heading">
          <h3>{details.company}{!details.scamSignal && ` · ${details.role}`}</h3>
          {!details.scamSignal && <span>{details.location}</span>}
        </div>
        {details.scamSignal ? <p>{details.scamReason}</p> : <>
          <div className="match-factors">
            {([
              ['Skills', details.breakdown.technical],
              ['Experience', details.breakdown.experience],
              ['Location fit', details.breakdown.location],
            ] as const).map(([label, score]) => <div key={label}><span>{label}</span><strong>{score}%</strong></div>)}
          </div>
          <p>{details.missingSkills.length ? `Skills to build: ${details.missingSkills.join(', ')}` : 'No stated skill gaps.'}</p>
          <details key={details.id}>
            <summary>Eligibility and scoring details</summary>
            <ul>{[...new Set([...details.eligibilityReasons, ...(details.evidence ?? [])])].map(reason => <li key={reason}>{reason}</li>)}</ul>
          </details>
          {details.source === 'catalog' && <p className="match-note">Practice listing. Dates and requirements are illustrative.</p>}
        </>}
        {canPrepare && <div className="portal-inline-actions">
          <button className="pill" onClick={() => { selectOpportunity(details); setEditorOpen(true); }}>Edit draft</button>
          <button className="pill pill--light" onClick={() => { selectOpportunity(details); setView('app-apply'); }}>
            Guided apply <ArrowUpRight size={13} aria-hidden="true" />
          </button>
        </div>}
      </section>}
    </div>
  );
}
