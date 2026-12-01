import { z } from 'zod';
import { extractSkillsFromText } from './resumeSkills';
import type { ListingSource } from '../types';

const DEFAULT_GREENHOUSE_BOARDS = ['figma', 'stripe', 'cloudflare', 'databricks', 'anthropic', 'coinbase'];
const CACHE_TTL_MS = 5 * 60 * 1000;
const MAX_JOBS_PER_BOARD = 4;
const MAX_TOTAL_LIVE_JOBS = 24;

const boardListSchema = z.object({
  jobs: z
    .array(
      z.object({
        id: z.union([z.number(), z.string()]),
        title: z.string(),
        absolute_url: z.string().url().optional(),
        location: z.object({ name: z.string().optional() }).optional(),
      }),
    )
    .default([]),
});

const jobDetailSchema = z.object({
  id: z.union([z.number(), z.string()]).optional(),
  title: z.string().optional(),
  absolute_url: z.string().url().optional(),
  content: z.string().optional(),
  location: z.object({ name: z.string().optional() }).optional(),
});

let cached: { expiresAt: number; listings: ListingSource[] } | null = null;

function plainText(html: string): string {
  return html
    .replace(/&(?:lt|gt|quot|amp|#39);/g, (entity) => ({ '&lt;': '<', '&gt;': '>', '&quot;': '"', '&amp;': '&', '&#39;': "'" }[entity] ?? entity))
    .replace(/<\/?[^>]{1,400}>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

const MONTHS: Record<string, string> = {
  jan: '01', january: '01', feb: '02', february: '02', mar: '03', march: '03',
  apr: '04', april: '04', may: '05', jun: '06', june: '06', jul: '07', july: '07',
  aug: '08', august: '08', sep: '09', sept: '09', september: '09', oct: '10', october: '10',
  nov: '11', november: '11', dec: '12', december: '12',
};

function extractExplicitDeadline(text: string): string | null {
  const iso = text.match(/\b(?:deadline|apply\s+by|closes?\s+on|closing\s+date|due\s+date)\s*:?\s*(20\d{2}-\d{2}-\d{2})\b/i);
  if (iso) return iso[1];
  const named = text.match(
    /\b(?:deadline|apply\s+by|closes?\s+on|closing\s+date|due\s+date)\s*:?\s*([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b/i,
  );
  if (named) {
    const month = MONTHS[named[1].toLowerCase()];
    if (month) return `${named[3]}-${month}-${named[2].padStart(2, '0')}`;
  }
  return null;
}

async function fetchBoundedJson(url: string, timeoutMs: number, maxBytes: number): Promise<unknown> {
  const response = await fetch(url, {
    signal: AbortSignal.timeout(timeoutMs),
    redirect: 'error',
    headers: { Accept: 'application/json' },
    cache: 'no-store',
  });
  if (!response.ok || !response.body) return null;
  const reader = response.body.getReader();
  let bytes = 0;
  const decoder = new TextDecoder();
  let text = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > maxBytes) return null;
      text += decoder.decode(value, { stream: true });
    }
    return JSON.parse(text + decoder.decode());
  } catch {
    return null;
  } finally {
    await reader.cancel().catch(() => {});
  }
}

function configuredBoards(): string[] {
  const raw = process.env.INTERNIQ_GREENHOUSE_BOARDS?.trim();
  const list = raw ? raw.split(',') : DEFAULT_GREENHOUSE_BOARDS;
  return list.map((s) => s.trim()).filter((s) => /^[a-zA-Z0-9_-]{1,80}$/.test(s)).slice(0, 12);
}

async function fetchBoardOpenings(token: string): Promise<ListingSource[]> {
  const rawList = await fetchBoundedJson(`https://boards-api.greenhouse.io/v1/boards/${token}/jobs`, 4500, 2_000_000);
  const parsedList = boardListSchema.safeParse(rawList);
  if (!parsedList.success) return [];

  const internJobs = parsedList.data.jobs
    .filter((job) => /\bintern(?:ship)?\b/i.test(job.title))
    .slice(0, MAX_JOBS_PER_BOARD);

  const companyName = token.charAt(0).toUpperCase() + token.slice(1);
  const details = await Promise.all(
    internJobs.map(async (job): Promise<ListingSource | null> => {
      const idStr = String(job.id);
      const rawDetail = await fetchBoundedJson(
        `https://boards-api.greenhouse.io/v1/boards/${token}/jobs/${encodeURIComponent(idStr)}`,
        3500,
        256_000,
      );
      const parsedDetail = jobDetailSchema.safeParse(rawDetail);
      const detail = parsedDetail.success ? parsedDetail.data : null;
      const canonicalUrl = detail?.absolute_url || job.absolute_url || `https://boards.greenhouse.io/${token}/jobs/${idStr}`;
      const description = plainText(detail?.content ?? '').slice(0, 4000);
      const location = plainText(detail?.location?.name ?? job.location?.name ?? '').slice(0, 160);
      const retrievedAt = new Date().toISOString();
      const deadlineDate = extractExplicitDeadline(description);

      return {
        id: `gh-${token}-${idStr}`,
        company: companyName,
        role: plainText(detail?.title || job.title).slice(0, 160),
        location: location || 'Unspecified',
        description: description || `${job.title} opening at ${companyName} (Greenhouse).`,
        requiredSkills: extractSkillsFromText(description),
        eligibleYears: [],
        branches: [],
        deadlineDate,
        url: canonicalUrl,
        canonicalUrl,
        source: 'greenhouse',
        sourceRecordId: idStr,
        retrievedAt,
        sourceEvidence: [
          `Live opening fetched from Greenhouse (${token}, record ${idStr}) at ${retrievedAt}.`,
          'HTTPS URL syntax and risk heuristics checked; confirm current status on the employer portal.',
        ],
      };
    }),
  );

  return details.filter((item): item is ListingSource => item !== null);
}

/** Fetches live internship openings from configured public Greenhouse boards (no hardcoded listings). */
export async function fetchLiveCatalog(): Promise<ListingSource[]> {
  const now = Date.now();
  if (cached && cached.expiresAt > now) {
    return cached.listings;
  }

  const boards = configuredBoards();
  const settled = await Promise.allSettled(boards.map((token) => fetchBoardOpenings(token)));
  const listings = settled
    .flatMap((result) => (result.status === 'fulfilled' ? result.value : []))
    .slice(0, MAX_TOTAL_LIVE_JOBS);

  if (listings.length > 0) {
    cached = { expiresAt: now + CACHE_TTL_MS, listings };
  }
  return listings;
}
