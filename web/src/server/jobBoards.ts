import { z } from 'zod';
import {
  detectWorkMode,
  extractEligibleBranches,
  extractEligibleYears,
  extractExplicitDeadline,
  extractMinGpa,
} from './listingMetadata';
import { extractSkillsFromText } from './resumeSkills';
import type { ListingSource, SourceHealth, StudentProfile } from '../types';

const publicJob = z.object({
  title: z.string().optional(),
  text: z.string().optional(),
  description: z.string().optional(),
  descriptionPlain: z.string().optional(),
  content: z.string().optional(),
  location: z.object({ name: z.string().optional() }).optional(),
  categories: z.object({ location: z.string().optional() }).optional(),
});

const greenhouseListSchema = z.object({
  jobs: z
    .array(
      z.object({
        id: z.union([z.number(), z.string()]),
        title: z.string(),
        absolute_url: z.string().url().optional(),
        updated_at: z.string().optional(),
        location: z.object({ name: z.string().optional() }).optional(),
      }),
    )
    .default([]),
});

const greenhouseDetailSchema = z.object({
  id: z.union([z.number(), z.string()]).optional(),
  title: z.string().optional(),
  absolute_url: z.string().url().optional(),
  updated_at: z.string().optional(),
  content: z.string().optional(),
  location: z.object({ name: z.string().optional() }).optional(),
});

const leverPostingSchema = z.array(
  z.object({
    id: z.string(),
    text: z.string(),
    hostedUrl: z.string().url().optional(),
    createdAt: z.number().optional(),
    descriptionPlain: z.string().optional(),
    description: z.string().optional(),
    categories: z
      .object({
        location: z.string().optional(),
        commitment: z.string().optional(),
        team: z.string().optional(),
      })
      .optional(),
  }),
);

export function plainText(text: string) {
  return text
    .replace(/&(?:lt|gt|quot|amp|#39);/g, (entity) => ({ '&lt;': '<', '&gt;': '>', '&quot;': '"', '&amp;': '&', '&#39;': "'" }[entity] ?? entity))
    .replace(/<\/?[^>]{1,400}>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

async function fetchJsonWithRetry(
  url: string,
  timeoutMs: number,
  maxBytes: number,
  signal?: AbortSignal,
): Promise<{ ok: true; data: unknown } | { ok: false; status: number; rateLimited: boolean; error: string }> {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const combined = signal ? AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]) : AbortSignal.timeout(timeoutMs);
      const response = await fetch(url, {
        signal: combined,
        redirect: 'error',
        headers: { Accept: 'application/json' },
        cache: 'no-store',
      });
      if (response.status === 429 || response.status >= 500) {
        if (attempt === 0) {
          await new Promise((r) => setTimeout(r, 250));
          continue;
        }
        return {
          ok: false,
          status: response.status,
          rateLimited: response.status === 429,
          error: response.status === 429 ? 'Rate limited by provider (HTTP 429).' : `Provider error (HTTP ${response.status}).`,
        };
      }
      if (!response.ok || !response.body) {
        return { ok: false, status: response.status, rateLimited: false, error: `HTTP ${response.status}` };
      }
      const reader = response.body.getReader();
      let bytes = 0;
      const decoder = new TextDecoder();
      let text = '';
      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          bytes += value.byteLength;
          if (bytes > maxBytes) {
            return { ok: false, status: 413, rateLimited: false, error: 'Response exceeded byte limit.' };
          }
          text += decoder.decode(value, { stream: true });
        }
        return { ok: true, data: JSON.parse(text + decoder.decode()) };
      } finally {
        await reader.cancel().catch(() => {});
      }
    } catch (err) {
      if (attempt === 0 && !(signal?.aborted)) {
        await new Promise((r) => setTimeout(r, 200));
        continue;
      }
      return {
        ok: false,
        status: 0,
        rateLimited: false,
        error: err instanceof Error ? err.message : 'Network timeout or connection error.',
      };
    }
  }
  return { ok: false, status: 0, rateLimited: false, error: 'Request failed.' };
}

export async function readKnownJob(url: URL) {
  const path = url.pathname.split('/').filter(Boolean);
  const [tenant, slug, id] = path;
  if (!tenant || !/^[a-zA-Z0-9_-]{1,80}$/.test(tenant)) return undefined;
  let api: URL;
  let provider: 'greenhouse' | 'lever';
  let recordId: string;
  if (['boards.greenhouse.io', 'job-boards.greenhouse.io'].includes(url.hostname)
    && slug === 'jobs' && id && /^\d{1,20}$/.test(id)) {
    api = new URL(`https://boards-api.greenhouse.io/v1/boards/${tenant}/jobs/${id}`);
    provider = 'greenhouse';
    recordId = id;
  } else if (['jobs.lever.co', 'jobs.eu.lever.co'].includes(url.hostname) && slug && /^[a-f\d-]{36}$/i.test(slug)) {
    const host = url.hostname === 'jobs.eu.lever.co' ? 'api.eu.lever.co' : 'api.lever.co';
    api = new URL(`https://${host}/v0/postings/${tenant}/${slug}`);
    api.searchParams.set('mode', 'json');
    provider = 'lever';
    recordId = slug;
  } else return undefined;

  const res = await fetchJsonWithRetry(api.href, 3500, 256_000);
  if (!res.ok) return undefined;
  const parsed = publicJob.safeParse(res.data);
  if (!parsed.success) return undefined;
  const job = parsed.data;
  return {
    source: provider,
    sourceRecordId: recordId,
    canonicalUrl: url.href,
    retrievedAt: new Date().toISOString(),
    role: plainText(job.title ?? job.text ?? '').slice(0, 160),
    company: tenant,
    location: plainText(job.location?.name ?? job.categories?.location ?? '').slice(0, 160),
    description: plainText(job.descriptionPlain ?? job.content ?? job.description ?? '').slice(0, 4000),
  };
}

function internTitleRelevance(title: string, location: string, profile?: StudentProfile): number {
  const t = title.toLowerCase();
  const l = location.toLowerCase();
  let score = 0;
  if (/\b(?:software|engineer|engineering|developer|swe|sde|backend|frontend|full[- ]?stack|ai|ml|machine learning|data|cloud|security|platform|systems|infrastructure|research)\b/.test(t)) {
    score += 10;
  }
  if (/\b(?:legal|tax|communications|sales|marketing|recruiting|hr|people|finance|accounting|facilities|phd|high\s+school)\b/.test(t)) {
    score -= 8;
  }
  if (/\b(?:india|bengaluru|bangalore|hyderabad|pune|delhi|mumbai|remote)\b/.test(l)) {
    score += 4;
  }
  if (profile) {
    for (const role of profile.rolesPreference) {
      const core = role.toLowerCase().replace(/\s*intern\b/i, '').trim();
      if (core && t.includes(core)) score += 6;
    }
    if (profile.naturalLanguageGoal) {
      for (const word of profile.naturalLanguageGoal.toLowerCase().split(/\W+/)) {
        if (word.length > 2 && (t.includes(word) || l.includes(word))) score += 3;
      }
    }
  }
  return score;
}

export async function fetchGreenhouseBoard(
  token: string,
  options: { maxJobs?: number; profile?: StudentProfile; signal?: AbortSignal } = {},
): Promise<{ listings: ListingSource[]; health: SourceHealth }> {
  const retrievedAt = new Date().toISOString();
  const res = await fetchJsonWithRetry(
    `https://boards-api.greenhouse.io/v1/boards/${encodeURIComponent(token)}/jobs`,
    4500,
    2_000_000,
    options.signal,
  );
  if (!res.ok) {
    return {
      listings: [],
      health: {
        source: 'greenhouse',
        target: token,
        status: res.rateLimited ? 'rate_limited' : 'error',
        count: 0,
        retrievedAt,
        error: res.error,
      },
    };
  }

  const parsedList = greenhouseListSchema.safeParse(res.data);
  if (!parsedList.success) {
    return {
      listings: [],
      health: { source: 'greenhouse', target: token, status: 'error', count: 0, retrievedAt, error: 'Malformed Greenhouse payload.' },
    };
  }

  const internJobs = parsedList.data.jobs
    .filter((job) => /\bintern(?:ship|s)?\b/i.test(job.title))
    .sort(
      (a, b) =>
        internTitleRelevance(b.title, b.location?.name ?? '', options.profile) -
        internTitleRelevance(a.title, a.location?.name ?? '', options.profile),
    )
    .slice(0, options.maxJobs ?? 8);

  if (!internJobs.length) {
    return {
      listings: [],
      health: { source: 'greenhouse', target: token, status: 'empty', count: 0, retrievedAt },
    };
  }

  const companyName = token.charAt(0).toUpperCase() + token.slice(1);
  const listings = (
    await Promise.all(
      internJobs.map(async (job): Promise<ListingSource | null> => {
        const idStr = String(job.id);
        const detailRes = await fetchJsonWithRetry(
          `https://boards-api.greenhouse.io/v1/boards/${encodeURIComponent(token)}/jobs/${encodeURIComponent(idStr)}`,
          3500,
          256_000,
          options.signal,
        );
        const detail = detailRes.ok ? greenhouseDetailSchema.safeParse(detailRes.data).data : null;
        const canonicalUrl = detail?.absolute_url || job.absolute_url || `https://boards.greenhouse.io/${token}/jobs/${idStr}`;
        const description = plainText(detail?.content ?? '').slice(0, 4000);
        const location = plainText(detail?.location?.name ?? job.location?.name ?? '').slice(0, 160) || 'Unspecified';
        const gpa = extractMinGpa(description);
        const now = new Date().toISOString();

        return {
          id: `gh-${token}-${idStr}`,
          company: companyName,
          role: plainText(detail?.title || job.title).slice(0, 160),
          location,
          description: description || `${job.title} opening at ${companyName} (Greenhouse).`,
          requiredSkills: extractSkillsFromText(description),
          workMode: detectWorkMode(location, description),
          eligibleYears: extractEligibleYears(description),
          branches: extractEligibleBranches(description),
          deadlineDate: extractExplicitDeadline(description),
          postingDate: detail?.updated_at ?? job.updated_at ?? null,
          lastCheckedAt: now,
          ...gpa,
          url: canonicalUrl,
          canonicalUrl,
          source: 'greenhouse',
          sourceRecordId: idStr,
          retrievedAt: now,
          sourceEvidence: [
            `Live opening fetched from Greenhouse (${token}, record ${idStr}) at ${now}.`,
            'HTTPS URL syntax and risk heuristics checked; confirm active status on the official portal.',
          ],
        };
      }),
    )
  ).filter((item): item is ListingSource => item !== null);

  return {
    listings,
    health: {
      source: 'greenhouse',
      target: token,
      status: listings.length ? 'ok' : 'empty',
      count: listings.length,
      retrievedAt,
    },
  };
}

export async function fetchLeverSite(
  site: string,
  options: { maxJobs?: number; signal?: AbortSignal } = {},
): Promise<{ listings: ListingSource[]; health: SourceHealth }> {
  const retrievedAt = new Date().toISOString();
  const res = await fetchJsonWithRetry(
    `https://api.lever.co/v0/postings/${encodeURIComponent(site)}?mode=json`,
    5000,
    3_000_000,
    options.signal,
  );
  if (!res.ok) {
    return {
      listings: [],
      health: {
        source: 'lever',
        target: site,
        status: res.rateLimited ? 'rate_limited' : 'error',
        count: 0,
        retrievedAt,
        error: res.error,
      },
    };
  }

  const parsed = leverPostingSchema.safeParse(res.data);
  if (!parsed.success) {
    return {
      listings: [],
      health: { source: 'lever', target: site, status: 'error', count: 0, retrievedAt, error: 'Malformed Lever payload.' },
    };
  }

  const internJobs = parsed.data
    .filter((job) => /\bintern(?:ship|s)?\b/i.test(job.text) || /\bintern\b/i.test(job.categories?.commitment ?? ''))
    .slice(0, options.maxJobs ?? 8);

  if (!internJobs.length) {
    return {
      listings: [],
      health: { source: 'lever', target: site, status: 'empty', count: 0, retrievedAt },
    };
  }

  const companyName = site.charAt(0).toUpperCase() + site.slice(1);
  const listings: ListingSource[] = internJobs.map((job) => {
    const description = plainText(job.descriptionPlain ?? job.description ?? '').slice(0, 4000);
    const location = plainText(job.categories?.location ?? '').slice(0, 160) || 'Unspecified';
    const canonicalUrl = job.hostedUrl || `https://jobs.lever.co/${site}/${job.id}`;
    const gpa = extractMinGpa(description);
    const postingDate = job.createdAt ? new Date(job.createdAt).toISOString().slice(0, 10) : null;

    return {
      id: `lever-${site}-${job.id}`,
      company: companyName,
      role: plainText(job.text).slice(0, 160),
      location,
      description: description || `${job.text} opening at ${companyName} (Lever).`,
      requiredSkills: extractSkillsFromText(description),
      workMode: detectWorkMode(location, description),
      eligibleYears: extractEligibleYears(description),
      branches: extractEligibleBranches(description),
      deadlineDate: extractExplicitDeadline(description),
      postingDate,
      lastCheckedAt: retrievedAt,
      ...gpa,
      url: canonicalUrl,
      canonicalUrl,
      source: 'lever',
      sourceRecordId: job.id,
      retrievedAt,
      sourceEvidence: [
        `Live opening fetched from Lever (${site}, record ${job.id}) at ${retrievedAt}.`,
        'HTTPS URL syntax and risk heuristics checked; confirm active status on the official portal.',
      ],
    };
  });

  return {
    listings,
    health: {
      source: 'lever',
      target: site,
      status: 'ok',
      count: listings.length,
      retrievedAt,
    },
  };
}

export async function revalidateLiveListing(input: {
  url: string;
  source?: ListingSource['source'];
  sourceRecordId?: string;
}): Promise<{ status: 'active' | 'closed' | 'unknown'; checkedAt: string; reason: string }> {
  const checkedAt = new Date().toISOString();
  let parsedUrl: URL;
  try {
    parsedUrl = new URL(input.url);
  } catch {
    return { status: 'closed', checkedAt, reason: 'Invalid listing URL.' };
  }

  const job = await readKnownJob(parsedUrl);
  if (job) {
    return {
      status: 'active',
      checkedAt,
      reason: `Confirmed active ${job.source} record (${job.sourceRecordId}) for ${job.role}.`,
    };
  }

  if (
    ['boards.greenhouse.io', 'job-boards.greenhouse.io', 'jobs.lever.co', 'jobs.eu.lever.co'].includes(
      parsedUrl.hostname,
    )
  ) {
    return {
      status: 'closed',
      checkedAt,
      reason: 'Listing is no longer available or has closed on the ATS board.',
    };
  }

  return {
    status: 'unknown',
    checkedAt,
    reason: 'External URL syntax checked; active status could not be verified via an ATS API.',
  };
}

const simplifyListingSchema = z.object({
  id: z.string(),
  company_name: z.string(),
  title: z.string(),
  url: z.string().url(),
  locations: z.array(z.string()).default([]),
  terms: z.array(z.string()).default([]),
  category: z.string().optional(),
  sponsorship: z.string().optional(),
  degrees: z.array(z.string()).default([]),
  active: z.boolean().optional(),
  is_visible: z.boolean().optional(),
  date_posted: z.number().optional(),
  date_updated: z.number().optional(),
});

const arbeitnowSchema = z.object({
  data: z
    .array(
      z.object({
        slug: z.string(),
        company_name: z.string(),
        title: z.string(),
        description: z.string().default(''),
        remote: z.boolean().optional(),
        url: z.string().url(),
        tags: z.array(z.string()).default([]),
        location: z.string().default(''),
      }),
    )
    .default([]),
});

export async function fetchSimplifyJobsDiscovery(
  options: { profile?: StudentProfile; maxDirectJobs?: number; maxBoards?: number; signal?: AbortSignal } = {},
): Promise<{
  listings: ListingSource[];
  greenhouseBoards: string[];
  leverSites: string[];
  health: SourceHealth;
}> {
  const retrievedAt = new Date().toISOString();
  const maxDirectJobs = options.maxDirectJobs ?? 30;
  const maxBoards = options.maxBoards ?? 8;
  const res = await fetchJsonWithRetry(
    'https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json',
    7000,
    15 * 1024 * 1024,
    options.signal,
  );
  if (!res.ok) {
    return {
      listings: [],
      greenhouseBoards: [],
      leverSites: [],
      health: {
        source: 'url',
        target: 'simplify-internships',
        status: res.rateLimited ? 'rate_limited' : 'error',
        count: 0,
        retrievedAt,
        error: res.error,
      },
    };
  }
  if (!Array.isArray(res.data)) {
    return {
      listings: [],
      greenhouseBoards: [],
      leverSites: [],
      health: { source: 'url', target: 'simplify-internships', status: 'error', count: 0, retrievedAt, error: 'Malformed SimplifyJobs payload.' },
    };
  }

  const active: z.infer<typeof simplifyListingSchema>[] = [];
  for (const raw of res.data) {
    const parsed = simplifyListingSchema.safeParse(raw);
    if (parsed.success && parsed.data.active && parsed.data.is_visible) {
      active.push(parsed.data);
    }
  }

  active.sort((a, b) => {
    const relA = internTitleRelevance(a.title, a.locations.join(', '), options.profile);
    const relB = internTitleRelevance(b.title, b.locations.join(', '), options.profile);
    if (relB !== relA) return relB - relA;
    return (b.date_updated ?? b.date_posted ?? 0) - (a.date_updated ?? a.date_posted ?? 0);
  });

  const ghSet = new Set<string>();
  const leverSet = new Set<string>();
  const directListings: ListingSource[] = [];

  for (const item of active) {
    const ghMatch = item.url.match(/(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io\/([a-zA-Z0-9_-]+)/i);
    if (ghMatch) {
      if (ghSet.size < maxBoards) ghSet.add(ghMatch[1].toLowerCase());
      continue;
    }
    const leverMatch = item.url.match(/jobs\.(?:eu\.)?lever\.co\/([a-zA-Z0-9_-]+)/i);
    if (leverMatch) {
      if (leverSet.size < 4) leverSet.add(leverMatch[1].toLowerCase());
      continue;
    }
    if (directListings.length < maxDirectJobs) {
      const location = (item.locations.join(', ') || 'Remote / See posting').slice(0, 160);
      const desc = [
        `${item.company_name} — ${item.title}.`,
        item.category ? `Category: ${item.category}.` : '',
        item.terms.length ? `Terms: ${item.terms.join(', ')}.` : '',
        item.degrees.length ? `Degrees: ${item.degrees.join(', ')}.` : '',
        item.sponsorship ? `Sponsorship: ${item.sponsorship}.` : '',
        `Locations: ${location}.`,
      ]
        .filter(Boolean)
        .join(' ')
        .slice(0, 4000);
      directListings.push({
        id: `simplify-${item.id}`.slice(0, 120),
        company: item.company_name.slice(0, 160),
        role: item.title.slice(0, 160),
        location,
        description: desc,
        requiredSkills: extractSkillsFromText(`${item.title} ${item.category ?? ''}`),
        requiredSkillWeights: {},
        eligibleYears: extractEligibleYears(`${item.title} ${item.terms.join(' ')}`),
        branches: extractEligibleBranches(`${item.title} ${item.category ?? ''}`),
        deadlineDate: null,
        url: item.url,
        canonicalUrl: item.url,
        source: 'url',
        sourceRecordId: item.id.slice(0, 120),
        retrievedAt,
        workMode: detectWorkMode(location, desc),
        sourceEvidence: [`Discovered dynamically via live SimplifyJobs feed (${item.company_name})`],
      });
    }
  }

  return {
    listings: directListings,
    greenhouseBoards: Array.from(ghSet),
    leverSites: Array.from(leverSet),
    health: {
      source: 'url',
      target: 'simplify-internships',
      status: directListings.length > 0 || ghSet.size > 0 ? 'ok' : 'empty',
      count: directListings.length,
      retrievedAt,
    },
  };
}

export async function fetchArbeitnowInternships(
  options: { profile?: StudentProfile; maxJobs?: number; signal?: AbortSignal } = {},
): Promise<{ listings: ListingSource[]; health: SourceHealth }> {
  const retrievedAt = new Date().toISOString();
  const maxJobs = options.maxJobs ?? 15;
  const res = await fetchJsonWithRetry(
    'https://www.arbeitnow.com/api/job-board-api',
    5000,
    3 * 1024 * 1024,
    options.signal,
  );
  if (!res.ok) {
    return {
      listings: [],
      health: {
        source: 'url',
        target: 'arbeitnow',
        status: res.rateLimited ? 'rate_limited' : 'error',
        count: 0,
        retrievedAt,
        error: res.error,
      },
    };
  }
  const parsed = arbeitnowSchema.safeParse(res.data);
  if (!parsed.success) {
    return {
      listings: [],
      health: { source: 'url', target: 'arbeitnow', status: 'error', count: 0, retrievedAt, error: 'Malformed Arbeitnow payload.' },
    };
  }

  const interns = parsed.data.data
    .filter((job) => /\bintern(?:ship)?\b/i.test(job.title))
    .sort((a, b) => internTitleRelevance(b.title, b.location, options.profile) - internTitleRelevance(a.title, a.location, options.profile))
    .slice(0, maxJobs);

  const listings: ListingSource[] = interns.map((job) => {
    const desc = plainText(job.description).slice(0, 4000);
    const location = (job.remote ? `${job.location ? `${job.location} / ` : ''}Remote` : job.location || 'See posting').slice(0, 160);
    const gpa = extractMinGpa(desc);
    return {
      id: `arbeitnow-${job.slug}`.slice(0, 120),
      company: job.company_name.slice(0, 160),
      role: job.title.slice(0, 160),
      location,
      description: desc,
      requiredSkills: extractSkillsFromText(`${job.title} ${job.tags.join(' ')} ${desc}`),
      requiredSkillWeights: {},
      eligibleYears: extractEligibleYears(`${job.title} ${desc}`),
      branches: extractEligibleBranches(`${job.title} ${desc}`),
      deadlineDate: extractExplicitDeadline(desc),
      ...(gpa ? { minGpa: gpa.minGpa, gpaScale: gpa.gpaScale } : {}),
      url: job.url,
      canonicalUrl: job.url,
      source: 'url',
      sourceRecordId: job.slug.slice(0, 120),
      retrievedAt,
      workMode: job.remote ? 'remote' : detectWorkMode(location, desc),
      sourceEvidence: [`Fetched live from Arbeitnow API (${job.company_name})`],
    };
  });

  return {
    listings,
    health: {
      source: 'url',
      target: 'arbeitnow',
      status: listings.length > 0 ? 'ok' : 'empty',
      count: listings.length,
      retrievedAt,
    },
  };
}
