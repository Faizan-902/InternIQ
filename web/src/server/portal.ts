import { isIP } from 'node:net';
import { createHash } from 'node:crypto';
import { parse } from 'csv-parse/sync';
import { z } from 'zod';
import type { InternshipOpportunity, ListingSource, StudentProfile } from '../types';
import { fetchLiveDiscovery } from './catalog';
import { readKnownJob } from './jobBoards';

const safeText = z.string().max(4000);
const word = z.string().trim().max(160);
const words = z.array(word).max(100);
const dateText = z.string().regex(/^\d{4}-\d{2}-\d{2}$/).nullable();
export const profileSchema = z.object({
  name: word, email: word, degree: word, institution: word.optional(),
  naturalLanguageGoal: safeText.optional(),
  currentYear: z.number().int().min(1).max(6).nullable().optional(),
  graduationYear: z.number().int().nullable(), skills: words,
  rolesPreference: words, locationsPreference: words,
  workModesPreference: z.array(z.enum(['remote', 'hybrid', 'onsite'])).max(3).optional(),
  minStipend: z.number().min(0).max(1_000_000).nullable().optional(),
  allowUnpaid: z.boolean().optional(), hardWorkMode: z.boolean().optional(), hardMinStipend: z.boolean().optional(),
  maxPackets: z.number().int().min(1).max(10).optional(),
  useFeedbackWeights: z.boolean().optional(),
  resumeParsed: z.boolean(),
  profileConfirmed: z.boolean().optional(), factsConfirmed: z.boolean().optional(), absentSkills: words.optional(),
  branch: word.optional(),
  projects: z.array(safeText).max(10).optional(),
  experience: z.array(safeText).max(15).optional(),
  certifications: z.array(word).max(20).optional(),
  achievements: z.array(safeText).max(15).optional(),
  fieldEvidence: z.record(z.string().max(80), z.object({ snippet: z.string().max(2000), confidence: z.enum(['high', 'medium', 'low']) })).optional(),
  extractionMetadata: z.object({ backend: z.string().max(100), provider: z.string().max(100).optional(), actual_model: z.string().max(160).optional() }).passthrough().optional(),
  extractionWarnings: z.array(z.string().max(1000)).max(6).optional(),
  rawFilename: word.optional(),
  customPreferences: words.optional(), skillsPreference: words.optional(),
  gpa: z.number().min(0).max(100).optional(), gpaScale: z.number().min(1).max(100).optional(),
});
const sourceSchema = z.object({
  id: word, company: word, role: word, location: word, description: safeText, requiredSkills: words,
  eligibleYears: z.array(z.number().int()).max(20), branches: words, deadlineDate: dateText,
  requiredSkillWeights: z.record(z.string().max(160), z.number().positive().finite()).optional(),
  minGpa: z.number().min(0).max(10).optional(), gpaScale: z.number().min(1).max(100).optional(),
  stipend: z.number().nonnegative().optional(), workMode: z.enum(['remote', 'hybrid', 'on_site', 'unknown']).optional(),
  stipendCurrency: z.string().max(12).optional(), postingDate: dateText.optional(),
  lastCheckedAt: z.string().max(80).optional(), availabilityStatus: z.enum(['active', 'closed', 'unknown']).optional(),
  url: safeText, source: z.enum(['catalog', 'csv', 'url', 'greenhouse', 'lever', 'adzuna', 'remotive', 'himalayas']),
  sourceRecordId: word.optional(), sourceTarget: z.string().max(80).regex(/^[a-zA-Z0-9_-]+$/).optional(), canonicalUrl: safeText.optional(), retrievedAt: word.optional(),
  sourceEvidence: z.array(safeText).max(20).optional(),
  requirementsReviewRequired: z.boolean().optional(),
});
export const runSchema = z.object({ profile: profileSchema, sources: z.array(sourceSchema).max(120).default([]) });
export const packetSchema = z.object({
  profile: profileSchema, opportunityId: word, listing: sourceSchema.optional(), tailoredBullets: z.array(safeText).max(12).optional(),
  coverLetter: safeText.optional(),
});

const dateMs = (text: string) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return null;
  const value = Date.parse(text + 'T00:00:00Z');
  return Number.isFinite(value) && new Date(value).toISOString().slice(0, 10) === text ? value : null;
};

export function parsePublicUrl(value: string) {
  let url: URL;
  try { url = new URL(value); } catch { throw new Error('Enter a complete public HTTPS URL.'); }
  const host = url.hostname.toLowerCase().replace(/\.$/, '');
  if (url.protocol !== 'https:' || url.username || url.password || url.port ||
      isIP(host.replace(/^\[|\]$/g, '')) || !host.includes('.') || /\.(?:local|localhost|internal|test|invalid)$/.test(host)) {
    throw new Error('Only public HTTPS job URLs are accepted.');
  }
  return url;
}

function createSource(fields: Omit<ListingSource, 'id'>): ListingSource {
  const canonical = fields.canonicalUrl || fields.url;
  const id = `import-${createHash('sha256').update(canonical || JSON.stringify(fields)).digest('hex').slice(0, 18)}`;
  return {
    ...fields,
    id,
    sourceRecordId: fields.sourceRecordId || id.slice(7, 19),
    canonicalUrl: canonical,
    retrievedAt: fields.retrievedAt || new Date().toISOString(),
  };
}

export async function importSources(input: { url?: string; csv_text?: string; description?: string }): Promise<ListingSource[]> {
  if (input.url) {
    const url = parsePublicUrl(input.url);
    const job = await readKnownJob(url);
    const sourceKind: ListingSource['source'] = job?.source ?? 'url';
    const retrievedAt = job?.retrievedAt ?? new Date().toISOString();
    return [createSource({
      company: job?.company || url.hostname, role: job?.role || 'Imported opportunity', location: job?.location || '',
      description: [input.description, job?.description].filter(Boolean).join(' ').slice(0, 4000),
      requiredSkills: [], eligibleYears: [], branches: [], deadlineDate: null,
      url: url.href, canonicalUrl: job?.canonicalUrl ?? url.href,
      source: sourceKind,
      sourceRecordId: job?.sourceRecordId ?? createHash('sha256').update(url.href).digest('hex').slice(0, 12),
      sourceTarget: job?.sourceTarget,
      retrievedAt,
      sourceEvidence: [
        `Source imported (${sourceKind}) at ${retrievedAt}; live availability unverified.`,
        'HTTPS URL syntax and risk heuristics checked; employer legitimacy is not guaranteed.',
      ],
    })];
  }
  if (!input.csv_text?.trim()) throw new Error('Choose a CSV file or enter a public job URL.');
  if (Buffer.byteLength(input.csv_text) > 512_000) throw new Error('CSV files must be 500 KB or smaller.');
  const rows = parse(input.csv_text, {
    columns: (names: string[]) => names.map((name) => name.trim().toLowerCase()), bom: true,
    skip_empty_lines: true, trim: true, max_record_size: 16000,
  }) as Record<string, string>[];
  if (rows.length > 100) throw new Error('Import at most 100 listings per CSV.');
  const retrievedAt = new Date().toISOString();
  const sourced = rows.map((row, index) => {
    const title = (row.title || row.role || '').trim();
    if (!title) throw new Error(`CSV row ${index + 2} needs a title or role.`);
    const url = row.url || row.canonical_url;
    const minGpa = row.min_gpa?.trim() ? Number(row.min_gpa) : undefined;
    const gpaScale = row.gpa_scale?.trim() ? Number(row.gpa_scale) : undefined;
    if (minGpa !== undefined && (!Number.isFinite(minGpa) || minGpa < 0 || minGpa > (gpaScale ?? 10)) ||
        gpaScale !== undefined && ![4, 10].includes(gpaScale)) {
      throw new Error(`CSV row ${index + 2} has an invalid GPA requirement or scale.`);
    }
    const split = (text?: string) => (text || '').split(/[,;]/).map((item) => item.trim()).filter(Boolean).slice(0, 30);
    const canonicalUrl = url ? parsePublicUrl(url).href : '';
    const recordId = (row.source_record_id || row.listing_id || `csv-row-${index + 1}`).trim().slice(0, 160);
    return createSource({
      stipend: row.stipend?.trim() && Number.isFinite(Number(row.stipend)) && Number(row.stipend) >= 0 ? Number(row.stipend) : undefined,
      workMode: ['remote', 'hybrid', 'on_site', 'unknown'].includes(row.work_mode) ? row.work_mode as ListingSource['workMode'] : undefined,
      company: (row.company || row.organization || '').slice(0, 160), role: title.slice(0, 160),
      location: (row.location || row.locations || '').slice(0, 160), description: (row.description || '').slice(0, 4000),
      deadlineDate: row.deadline && dateMs(row.deadline) !== null ? row.deadline : null,
      url: canonicalUrl, canonicalUrl, source: 'csv', sourceRecordId: recordId, retrievedAt,
      sourceEvidence: [
        `CSV imported (record ${recordId}) at ${retrievedAt}; live availability unverified.`,
        'CSV syntax and risk heuristics checked; employer legitimacy is not guaranteed.',
      ],
      requiredSkills: split(row.required_skills),
      branches: split(row.eligible_branches), minGpa, gpaScale,
      eligibleYears: split(row.eligible_years).map(Number).filter((year) => Number.isInteger(year) && year >= 1900 && year < 2200),
    });
  });
  if (!sourced.length) throw new Error('The CSV has no listings. Include a title column and at least one row.');
  return Array.from(new Map(sourced.map((item) => [item.id, item])).values());
}

export function riskReasons(listing: ListingSource) {
  const reasons: string[] = [];
  const disclosure = listing.description.replace(/\b(?:no|without)\s+(?:an?\s+)?(?:application|registration|training)\s+fee\b/gi, '');
  if (/\b(?:registration|training|application|processing)\s+fee\b|\b(?:payment required|must pay)\b/i.test(disclosure)) {
    reasons.push('Possible fee request in the posting.');
  }
  if (/\b(?:bank account (?:details|number)|one[- ]time password|upi pin)\b/i.test(disclosure)) {
    reasons.push('The posting mentions sensitive payment or account details.');
  }
  if (/\b[a-z\d._+-]+@(?:gmail|outlook|yahoo)\.com\b/i.test(disclosure)) reasons.push('Recruiter contact uses a public email provider.');
  if (!listing.company.trim() || /^(unknown|confidential|unverified portal listing)$/i.test(listing.company)) reasons.push('Employer identity is unverified.');
  if (listing.url) {
    try {
      const host = parsePublicUrl(listing.url).hostname;
      if (['bit.ly', 'tinyurl.com', 'forms.gle', 'docs.google.com'].some((domain) => host === domain || host.endsWith('.' + domain))) {
        reasons.push('Application points to a public form or link shortener.');
      }
    } catch { reasons.push('Application URL could not be verified.'); }
  }
  return reasons;
}

export async function mergeListings(
  sources: ListingSource[],
  options?: { profile?: StudentProfile; refresh?: boolean; signal?: AbortSignal },
) {
  const { listings: live } = await fetchLiveDiscovery(options);
  return Array.from(
    new Map(
      [...sources.filter((source) => source.source !== 'catalog'), ...live].map((source) => [
        source.canonicalUrl || source.url || source.id,
        source,
      ]),
    ).values(),
  );
}

export function opportunityToListingSource(opp: InternshipOpportunity): ListingSource {
  return {
    id: opp.id,
    company: opp.company,
    role: opp.role,
    location: opp.location,
    description: opp.description ?? '',
    requiredSkills: [...(opp.matchedSkills ?? []), ...(opp.missingSkills ?? []), ...(opp.unknownSkills ?? [])],
    eligibleYears: [],
    branches: [],
    deadlineDate: opp.deadlineDate ?? null,
    postingDate: opp.postingDate ?? null,
    lastCheckedAt: opp.lastCheckedAt,
    workMode: opp.workMode,
    stipend: opp.stipend,
    stipendCurrency: opp.stipendCurrency,
    url: opp.canonicalUrl || opp.applyUrl || '',
    canonicalUrl: opp.canonicalUrl || opp.applyUrl || '',
    source: opp.source ?? 'greenhouse',
    sourceRecordId: opp.sourceRecordId,
    sourceTarget: opp.sourceTarget,
    requirementsReviewRequired: opp.requirementsReviewRequired,
    retrievedAt: opp.retrievedAt,
    sourceEvidence: opp.evidence,
  };
}

export async function resolveListingFromSnapshot(
  snapshot: { sources?: ListingSource[]; opportunities?: InternshipOpportunity[] },
  opportunityId: string,
): Promise<ListingSource | undefined> {
  const fromSources = (snapshot.sources ?? []).find((item) => item.id === opportunityId);
  if (fromSources) return fromSources;
  const fromOpps = (snapshot.opportunities ?? []).find((item) => item.id === opportunityId);
  if (fromOpps) return opportunityToListingSource(fromOpps);
  return (await mergeListings(snapshot.sources ?? [])).find((item) => item.id === opportunityId);
}
