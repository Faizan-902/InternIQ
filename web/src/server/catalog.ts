import {
  fetchArbeitnowInternships,
  fetchGreenhouseBoard,
  fetchLeverSite,
  fetchSimplifyJobsDiscovery,
} from './jobBoards';
import type { ListingSource, SourceHealth, StudentProfile } from '../types';

const CACHE_TTL_MS = 5 * 60 * 1000;
const MAX_CONCURRENCY = 5;
const MAX_TOTAL_LIVE_JOBS = 60;

type CacheEntry = {
  expiresAt: number;
  retrievedAt: string;
  listings: ListingSource[];
  sourceHealth: SourceHealth[];
};

let cached: CacheEntry | null = null;
let inflight: Promise<{
  listings: ListingSource[];
  sourceHealth: SourceHealth[];
  retrievedAt: string;
}> | null = null;

function parseTargets(envVar: string | undefined): string[] {
  if (!envVar?.trim()) return [];
  return envVar
    .split(',')
    .map((s) => s.trim())
    .filter((s) => /^[a-zA-Z0-9_-]{1,80}$/.test(s))
    .slice(0, 12);
}

async function runBounded<T>(tasks: (() => Promise<T>)[], limit: number): Promise<T[]> {
  const results: T[] = [];
  let index = 0;
  async function worker() {
    while (index < tasks.length) {
      const current = index++;
      results[current] = await tasks[current]();
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, tasks.length) }, () => worker()));
  return results;
}

function relevancePriority(listing: ListingSource, profile?: StudentProfile): number {
  if (!profile) return 0;
  let score = 0;
  const text = `${listing.role} ${listing.description}`.toLowerCase();
  const loc = listing.location.toLowerCase();

  for (const role of profile.rolesPreference) {
    if (role && text.includes(role.toLowerCase().replace(/\s*intern\b/i, '').trim())) score += 4;
  }
  if (profile.naturalLanguageGoal) {
    const terms = profile.naturalLanguageGoal.toLowerCase().split(/\W+/).filter((t) => t.length > 2);
    for (const t of terms.slice(0, 10)) {
      if (text.includes(t) || loc.includes(t)) score += 2;
    }
  }
  for (const skill of profile.skills.slice(0, 15)) {
    if (listing.requiredSkills.some((rs) => rs.toLowerCase() === skill.toLowerCase())) score += 2;
  }
  for (const prefLoc of profile.locationsPreference) {
    if (prefLoc && loc.includes(prefLoc.toLowerCase())) score += 3;
  }
  if (/india|bengaluru|bangalore|hyderabad|pune|delhi|ncr|mumbai|remote/i.test(loc)) {
    score += 2;
  }
  return score;
}

function deduplicateListings(items: ListingSource[]): ListingSource[] {
  const seen = new Map<string, ListingSource>();
  for (const item of items) {
    const canonical = (item.canonicalUrl || item.url || '').replace(/\/+$/, '').toLowerCase();
    const signature = `${item.company.toLowerCase()}::${item.role.toLowerCase()}::${item.location.toLowerCase()}`;
    const key = canonical || signature;
    if (!seen.has(key)) {
      seen.set(key, item);
    }
  }
  return Array.from(seen.values());
}

/** Fetches live internship openings across Greenhouse and Lever with explicit health & freshness metadata. */
export async function fetchLiveDiscovery(options?: {
  profile?: StudentProfile;
  refresh?: boolean;
  signal?: AbortSignal;
}): Promise<{
  listings: ListingSource[];
  sourceHealth: SourceHealth[];
  cached: boolean;
  retrievedAt: string;
}> {
  const now = Date.now();
  if (!options?.refresh && cached && cached.expiresAt > now) {
    const ranked = [...cached.listings]
      .sort((a, b) => relevancePriority(b, options?.profile) - relevancePriority(a, options?.profile))
      .slice(0, MAX_TOTAL_LIVE_JOBS);
    return {
      listings: ranked,
      sourceHealth: cached.sourceHealth.map((h) => ({ ...h, cached: true })),
      cached: true,
      retrievedAt: cached.retrievedAt,
    };
  }

  const envGhBoards = parseTargets(process.env.INTERNIQ_GREENHOUSE_BOARDS);
  const envLeverSites = parseTargets(process.env.INTERNIQ_LEVER_SITES);

  if (!inflight) {
    inflight = (async () => {
      const [simplify, arbeitnow] = await Promise.all([
        process.env.INTERNIQ_SIMPLIFY_TERMS_ACKNOWLEDGED === '1'
          ? fetchSimplifyJobsDiscovery({ maxDirectJobs: 30, maxBoards: 8, signal: options?.signal })
          : Promise.resolve({ listings: [], greenhouseBoards: [], leverSites: [], health: { source: 'url' as const, target: 'simplify-internships', status: 'pending_authorization' as const, count: 0, retrievedAt: new Date().toISOString(), error: 'Disabled pending source access and redistribution terms review.' } }),
        process.env.INTERNIQ_ARBEITNOW_TERMS_ACKNOWLEDGED === '1'
          ? fetchArbeitnowInternships({ maxJobs: 15, signal: options?.signal })
          : Promise.resolve({ listings: [], health: { source: 'url' as const, target: 'arbeitnow', status: 'pending_authorization' as const, count: 0, retrievedAt: new Date().toISOString(), error: 'Disabled pending API usage and attribution terms review.' } }),
      ]);

      const ghBoards = Array.from(new Set([...envGhBoards, ...simplify.greenhouseBoards])).slice(0, 8);
      const leverSites = Array.from(new Set([...envLeverSites, ...simplify.leverSites])).slice(0, 4);

      const tasks = [
        ...ghBoards.map((token) => () => fetchGreenhouseBoard(token, { maxJobs: 8, signal: options?.signal })),
        ...leverSites.map((site) => () => fetchLeverSite(site, { maxJobs: 8, signal: options?.signal })),
      ];
      const atsResults = tasks.length ? await runBounded(tasks, MAX_CONCURRENCY) : [];
      const retrievedAt = new Date().toISOString();
      const listings = deduplicateListings([
        ...atsResults.flatMap((r) => r.listings),
        ...simplify.listings,
        ...arbeitnow.listings,
      ]);
      const sourceHealth = [
        simplify.health,
        arbeitnow.health,
        ...atsResults.map((r) => r.health),
      ];
      if (listings.length > 0) {
        cached = {
          expiresAt: Date.now() + CACHE_TTL_MS,
          retrievedAt,
          listings,
          sourceHealth,
        };
      }
      return { listings, sourceHealth, retrievedAt };
    })().finally(() => {
      inflight = null;
    });
  }

  const { listings: deduped, sourceHealth, retrievedAt } = await inflight;

  const prioritized = [...deduped]
    .sort((a, b) => relevancePriority(b, options?.profile) - relevancePriority(a, options?.profile))
    .slice(0, MAX_TOTAL_LIVE_JOBS);

  return {
    listings: prioritized,
    sourceHealth,
    cached: false,
    retrievedAt,
  };
}

export async function fetchLiveCatalog(): Promise<ListingSource[]> {
  return (await fetchLiveDiscovery()).listings;
}
