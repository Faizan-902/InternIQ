import { useEffect, useState } from 'react';
import { ArrowUpRight, Search } from 'lucide-react';
import { matchesTargetRole } from '../../lib/roleMatch';
import { matchesResume } from '../../lib/resumeMatch';
import { runDiscovery } from '../../lib/api/discovery';
import { useAppStore } from '../../store/useAppStore';
import { RankingFeedback } from './RankingFeedback';

const filters = [
  ['resume', 'Résumé matches'],
  ['preferred', 'Target roles'],
  ['all', 'All listings'],
  ['eligible', 'Eligible only'],
  ['location', 'Remote / Bengaluru'],
  ['scam', 'Scam flagged'],
] as const;

export function DiscoverPage({ portal = false }: { portal?: boolean }) {
  const {
    opportunities,
    opportunitiesRestored,
    profile,
    setOpportunities,
    selectedOpportunity,
    selectOpportunity,
    setPreviewOpportunity,
    setEditorOpen,
    setView,
    agentLog,
    activeRunId,
    agentRunning,
  } = useAppStore();
  const [refreshing, setRefreshing] = useState(false);
  const [refreshNote, setRefreshNote] = useState('');
  const latestHealth = [...agentLog].reverse().find((ev) => ev.sourceHealth?.length)?.sourceHealth;
  const degradedMode = agentLog.some((ev) => ev.degradedMode);

  const refreshLive = async () => {
    setRefreshing(true);
    setRefreshNote('');
    try {
      if (profile.profileConfirmed) {
        await runDiscovery();
        setRefreshNote(`Agent search completed at ${new Date().toLocaleTimeString()}.`);
        return;
      }
      const res = await fetch('/api/opportunities?refresh=1');
      if (!res.ok) throw new Error('Live refresh failed.');
      const items = (await res.json()) as typeof opportunities;
      setOpportunities(items);
      setRefreshNote(`Checked live sources at ${new Date().toLocaleTimeString()}.`);
    } catch (err) {
      setRefreshNote((err as Error).message);
    } finally {
      setRefreshing(false);
    }
  };
  const [filter, setFilter] = useState<(typeof filters)[number][0] | null>(null);
  const [query, setQuery] = useState('');
  const [showSearch, setShowSearch] = useState(portal);
  const targetRoles = profile.rolesPreference;
  const hasConfirmedResume = portal && profile.resumeParsed && profile.profileConfirmed;
  const availableFilters = filters.filter(([value]) => {
    if (value === 'resume') return hasConfirmedResume;
    if (value === 'preferred') return portal && targetRoles.length > 0;
    return portal || value !== 'scam';
  });
  const defaultFilter = hasConfirmedResume ? 'resume' : portal && targetRoles.length ? 'preferred' : 'all';
  const activeFilter = availableFilters.some(([value]) => value === filter) ? filter : defaultFilter;
  const resumeEvidence = new Map(
    activeFilter === 'resume' ? opportunities.map(item => [item.id, matchesResume(item, profile)] as const) : [],
  );
  const selected = selectedOpportunity;
  const collection = opportunities;
  const searchTerm = query.trim().toLowerCase();
  const filtered = collection.filter((item) => {
    const expiry = item.evidence?.find(value => value.startsWith('Himalayas feed expiry: '));
    if (expiry && Number(expiry.replace('Himalayas feed expiry: ', '')) * 1000 <= Date.now()) return false;
    if (searchTerm && !`${item.company} ${item.role} ${item.location}`.toLowerCase().includes(searchTerm)) return false;
    if (activeFilter === 'resume') return Boolean(resumeEvidence.get(item.id)?.length);
    if (activeFilter === 'preferred') return !item.scamSignal && item.eligible !== 'INELIGIBLE' && matchesTargetRole(item.role, targetRoles);
    if (activeFilter === 'eligible') return item.eligible === 'ELIGIBLE' && !item.scamSignal;
    if (activeFilter === 'location') return /bengaluru|bangalore|remote/i.test(item.location);
    if (activeFilter === 'scam') return item.scamSignal;
    return true;
  }).sort((a, b) => (resumeEvidence.get(b.id)?.length ?? 0) - (resumeEvidence.get(a.id)?.length ?? 0));

  // Filtering can hide a selected listing. Only display details and actions for visible results.
  const details = filtered.find((item) => item.id === selected.id) ?? filtered[0];
  useEffect(() => {
    if (details && details.id !== selected.id) {
      selectOpportunity(details);
    }
  }, [details, selectOpportunity, selected.id]);

  const canPrepare = portal && details && !details.scamSignal && details.eligible === 'ELIGIBLE';
  const canInspectApply = portal && details && !details.scamSignal && details.eligible !== 'INELIGIBLE';

  return (
    <div className="scene-copy scene-copy--discover">
      <div className="scene-index">{portal ? 'Your results' : 'Sample internship matches'}</div>
      {portal ? <h1>Discover internships</h1> : <h2>Find your <em>fit.</em></h2>}
      <div className="discovery-filter" aria-label="Listing filters">
        <button
          className="search-toggle"
          type="button"
          aria-label="Search listings"
          aria-expanded={showSearch}
          onClick={() => {
            setShowSearch(!showSearch);
            if (showSearch) setQuery('');
          }}
        >
          <Search aria-hidden="true" />
        </button>
        {availableFilters.map(([value, label]) => (
          <button
            key={value}
            type="button"
            aria-pressed={activeFilter === value}
            className={value === activeFilter ? 'filter-highlight' : undefined}
            onClick={() => {
              setPreviewOpportunity(null);
              setFilter(value);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {showSearch && (
        <input
          className="discovery-search"
          aria-label="Search company, role or location"
          placeholder="Search company, role or location"
          value={query}
          onChange={(event) => {
            setPreviewOpportunity(null);
            setQuery(event.target.value);
          }}
        />
      )}
      {portal && (
        <p className="match-note">
          Searches configured employer feeds and your imports.
          {activeFilter === 'resume' && ' Matches use your confirmed résumé skills, target roles, and preferred locations.'}
          {activeFilter === 'preferred' && ` Showing roles: ${targetRoles.join(', ')}.`}
        </p>
      )}
      {portal && opportunitiesRestored && <p className="match-note" role="status">Showing saved discovery results with their original retrieval times. Refresh live sources to check for changes. Preparing or approving a packet still requires fresh server checks.</p>}
      <div className="discovery-list" aria-label="Internship listings" onMouseLeave={() => setPreviewOpportunity(null)}>
        {filtered.map((item) => (
          <button
            key={item.id}
            type="button"
            className="discovery-row"
            aria-pressed={item.id === details?.id}
            data-flagged={item.scamSignal}
            onPointerEnter={() => setPreviewOpportunity(item)}
            onFocus={() => setPreviewOpportunity(item)}
            onBlur={() => setPreviewOpportunity(null)}
            onClick={() => {
              selectOpportunity(item);
              setPreviewOpportunity(null);
            }}
          >
            <span className="listing-name">
              {item.company}
              {!item.scamSignal && ` · ${item.role}`}
            </span>
            {item.scamSignal ? (
              <span className="listing-flag">Scam signal flagged</span>
            ) : (
              <>
                <span className="listing-status" data-eligible={item.eligible === 'ELIGIBLE'}>
                  {item.eligible === 'UNKNOWN' ? 'Eligibility needs review' : item.eligible === 'INELIGIBLE' ? 'Ineligible' : 'Eligible'}
                </span>
                <span className="listing-score">
                  {item.scoreAvailable === false ? 'Unranked' : `${item.matchScore}% match`}
                </span>
              </>
            )}
          </button>
        ))}
        {!filtered.length && (
          <p className="listing-empty">
            {activeFilter === 'resume' && !searchTerm && collection.length
              ? 'No listings from the available sources match your résumé, target roles, and preferred locations.'
              : activeFilter === 'preferred' && !searchTerm && collection.length
              ? 'No openings from the available sources match your target roles. Browse All listings or update your target roles in Profile.'
              : collection.length ? 'No listings match this filter.' : 'Open Profile and run discovery to see your matches.'}
          </p>
        )}
      </div>
      <p className="result-count" role="status">
        {filtered.length} {filtered.length === 1 ? 'result' : 'results'}
        {portal && (
          <>
            {' · '}
            <button type="button" className="text-action" disabled={refreshing || agentRunning} onClick={() => void refreshLive()}>
              {refreshing ? 'Checking live sources…' : profile.profileConfirmed ? 'Search live jobs with agent' : 'Refresh live openings'}
            </button>
          </>
        )}
      </p>
      {portal && activeRunId && <button type="button" className="text-action" disabled={agentRunning} onClick={() => {
        void runDiscovery(false, activeRunId).catch(error => setRefreshNote((error as Error).message));
      }}>Reconnect saved agent run</button>}
      {refreshNote && <p className="match-note" role="status">{refreshNote}</p>}
      {degradedMode && (
        <p className="match-note" role="status">
          Mode: Stateless Python verification (LangGraph multi-step orchestrator is not configured in this environment).
        </p>
      )}
      {latestHealth && (
        <details className="match-details">
          <summary>Live source health ({latestHealth.filter((s) => s.status === 'ok').length}/{latestHealth.length} active)</summary>
          <ul>
            {latestHealth.map((s) => (
              <li key={`${s.source}-${s.target}`}>
                {s.source}/{s.target}: <strong>{s.status}</strong> ({s.count} listings{s.cached ? ', 5m cache' : ', live'})
                {s.error ? ` — ${s.error}` : ''}
              </li>
            ))}
          </ul>
        </details>
      )}
      {details && (
        <section className="match-details" aria-label="Selected internship details">
          <div className="match-details-heading">
            <h3>
              {details.company}
              {!details.scamSignal && ` · ${details.role}`}
            </h3>
            {!details.scamSignal && <span>{details.location}</span>}
          </div>
          {details.scamSignal ? (
            <>
              <p>{details.scamReason}</p>
              <ul>
                {details.riskEvidence?.map((flag) => (
                  <li key={flag.code}>
                    {flag.explanation} — “{flag.evidence_snippet}”
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <>
              {details.scoreAvailable !== false && <div className="match-factors">
                {(details.factorScores
                  ? Object.entries(details.factorScores).map(
                      ([key, score]) =>
                        [
                          ({
                            skills: 'Skills',
                            semantic_fit: 'Semantic fit',
                            preference_fit: 'Preferences',
                            deadline: 'Deadline',
                          } as Record<string, string>)[key] || key,
                          score === null ? null : Math.round(score * 100),
                        ] as const,
                    )
                  : ([
                      ['Skills', details.breakdown.technical],
                      ['Experience', details.breakdown.experience],
                      ['Location fit', details.breakdown.location],
                    ] as const)
                ).map(([label, score]) => (
                  <div key={label}>
                    <span>{label}</span>
                    <strong>{score === null ? 'Unavailable' : `${score}%`}</strong>
                  </div>
                ))}
              </div>}
              {!!resumeEvidence.get(details.id)?.length && <p>Résumé skills found in the posting: {resumeEvidence.get(details.id)?.join(', ')}</p>}
              {!!details.matchedSkills?.length && <p>Confirmed skills: {details.matchedSkills.join(', ')}</p>}
              <p>
                {details.missingSkills.length
                  ? `Skills explicitly marked absent: ${details.missingSkills.join(', ')}`
                  : details.evidenceCoverage != null ? 'No required skills explicitly marked absent.' : null}
              </p>
              {!!details.unknownSkills?.length && <p>Unknown skill evidence: {details.unknownSkills.join(', ')}</p>}
              {details.evidenceCoverage != null && (
                <p>Skill evidence coverage: {Math.round(details.evidenceCoverage * 100)}%</p>
              )}
              {details.scoreAvailable !== false && details.weightsVersion && (
                <p className="match-note">
                  {details.weightsVersion} · {details.semanticBackend || 'Semantic evidence unavailable'}
                  {details.embeddingRevision && ` · model revision ${details.embeddingRevision}`}
                </p>
              )}
              {(details.eligible === 'UNKNOWN' || details.eligible === 'INELIGIBLE') && details.eligibilityReasons.length > 0 && (
                <div
                  className={details.eligible === 'INELIGIBLE' ? 'match-unknown-notice match-ineligible-notice' : 'match-unknown-notice'}
                  role="status"
                >
                  <p>
                    <strong>{details.eligible === 'INELIGIBLE' ? 'Eligibility decision' : 'What needs checking'}</strong> — {details.eligibilityReasons.join(' · ')}
                  </p>
                  {portal && details.eligibilityReasons.some(reason => /unspecified in profile|from the profile|candidate or listing branch/i.test(reason)) && (
                    <button type="button" className="text-action" onClick={() => setView('app-profile')}>
                      Review education / graduation year on Profile →
                    </button>
                  )}
                </div>
              )}
              <details key={details.id}>
                <summary>Eligibility and scoring details</summary>
                {details.weightsUsed && Object.keys(details.weightsUsed).length > 0 && (
                  <p>
                    Effective weights:{' '}
                    {Object.entries(details.weightsUsed)
                      .map(([factor, weight]) => `${factor}: ${Math.round(weight * 100)}%`)
                      .join(' · ')}
                  </p>
                )}
                <ul>
                  {[...new Set([...details.eligibilityReasons, ...(details.evidence ?? [])])].map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </details>
              {details.source === 'catalog' && (
                <p className="match-note">Practice listing. Dates and requirements are illustrative.</p>
              )}
              {details.source === 'himalayas' && <p className="match-note">Source — <a href="https://himalayas.app/" target="_blank" rel="noopener noreferrer">Himalayas</a>. Feed expiry is separate from the employer deadline.</p>}
              {details.source && details.source !== 'catalog' && (
                <p className="match-note">
                  Listing source: {details.source}
                  {details.sourceRecordId ? ` · Record: ${details.sourceRecordId}` : ''}
                  {details.retrievedAt ? ` · Retrieved: ${details.retrievedAt}` : ''}
                  {' · Source link recorded; confirm current availability and employer legitimacy.'}
                </p>
              )}
            </>
          )}
          {portal && <RankingFeedback key={details.id} opportunityId={details.id} />}
          {canInspectApply && (
            <div className="portal-inline-actions">
              {canPrepare && (
                <button
                  className="pill"
                  onClick={() => {
                    selectOpportunity(details);
                    setEditorOpen(true);
                  }}
                >
                  Edit draft
                </button>
              )}
              <button
                className="pill pill--light"
                onClick={() => {
                  selectOpportunity(details);
                  setView('app-apply');
                }}
              >
                {canPrepare ? 'Guided apply' : 'Review posting'} <ArrowUpRight size={13} aria-hidden="true" />
              </button>
            </div>
          )}
        </section>
      )}
      {portal && !!agentLog.length && (
        <details className="match-details match-trace">
          <summary>
            {agentLog.some((event) => event.node && event.runId) ? 'LangGraph execution trace' : 'Discovery trace'} (
            {agentLog.length} steps{activeRunId ? ` · Run ${activeRunId.slice(0, 8)}` : ''})
          </summary>
          <ul>
            {agentLog.map((ev, idx) => (
              <li key={`${ev.step}-${idx}`}>
                <strong>{ev.step}</strong> ({ev.agent}): {ev.message}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
