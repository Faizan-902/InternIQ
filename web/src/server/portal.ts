import { isIP } from 'node:net';
import { createHash } from 'node:crypto';
import { parse } from 'csv-parse/sync';
import { z } from 'zod';
import type { InternshipOpportunity, ListingSource, StudentProfile, TailoredPacket } from '../types';
import { catalog, trustedCatalog } from './catalog';
import { readKnownJob } from './jobBoards';

const safeText = z.string().max(4000);
const word = z.string().trim().max(160);
const words = z.array(word).max(100);
const dateText = z.string().regex(/^\d{4}-\d{2}-\d{2}$/).nullable();
export const profileSchema = z.object({
  name: word, email: word, degree: word, institution: word.optional(),
  graduationYear: z.number().int().nullable(), skills: words,
  rolesPreference: words, locationsPreference: words,
  workModesPreference: z.array(z.enum(['remote', 'hybrid', 'onsite'])).max(3).optional(),
  minStipend: z.number().min(0).max(1_000_000).nullable().optional(),
  allowUnpaid: z.boolean().optional(),
  maxPackets: z.number().int().min(1).max(10).optional(),
  useFeedbackWeights: z.boolean().optional(),
  resumeParsed: z.boolean(),
  profileConfirmed: z.boolean().optional(),
  branch: word.optional(),
  projects: z.array(safeText).max(10).optional(), rawFilename: word.optional(),
  customPreferences: words.optional(), skillsPreference: words.optional(),
  gpa: z.number().min(0).max(10).optional(), gpaScale: z.number().min(1).max(10).optional(),
});
const sourceSchema = z.object({
  id: word, company: word, role: word, location: word, description: safeText, requiredSkills: words,
  eligibleYears: z.array(z.number().int()).max(20), branches: words, deadlineDate: dateText,
  minGpa: z.number().min(0).max(10).optional(), gpaScale: z.number().min(1).max(10).optional(),
  url: safeText, source: z.enum(['catalog', 'csv', 'url']),
});
export const runSchema = z.object({ profile: profileSchema, sources: z.array(sourceSchema).max(120).default([]) });
export const packetSchema = z.object({
  profile: profileSchema, opportunityId: word, listing: sourceSchema.optional(), tailoredBullets: z.array(safeText).max(12).optional(),
  coverLetter: safeText.optional(),
});

const normalize = (text: string) => text.trim().toLowerCase().replace(/\s+/g, ' ');
const unique = (items: string[]) => Array.from(new Set(items.map(normalize).filter(Boolean)));
const terms = (text: string) => normalize(text).match(/[a-z\d+#.]+/g) || [];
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
  return { ...fields, id: `import-${createHash('sha256').update(fields.url || JSON.stringify(fields)).digest('hex').slice(0, 18)}` };
}

export async function importSources(input: { url?: string; csv_text?: string; description?: string }): Promise<ListingSource[]> {
  if (input.url) {
    const url = parsePublicUrl(input.url);
    const job = await readKnownJob(url);
    return [createSource({
      company: job?.company || url.hostname, role: job?.role || 'Imported opportunity', location: job?.location || '',
      description: [input.description, job?.description].filter(Boolean).join(' ').slice(0, 4000),
      requiredSkills: [], eligibleYears: [], branches: [], deadlineDate: null, url: url.href, source: 'url',
    })];
  }
  if (!input.csv_text?.trim()) throw new Error('Choose a CSV file or enter a public job URL.');
  if (Buffer.byteLength(input.csv_text) > 512_000) throw new Error('CSV files must be 500 KB or smaller.');
  const rows = parse(input.csv_text, {
    columns: (names: string[]) => names.map((name) => name.trim().toLowerCase()), bom: true,
    skip_empty_lines: true, trim: true, max_record_size: 16000,
  }) as Record<string, string>[];
  if (rows.length > 100) throw new Error('Import at most 100 listings per CSV.');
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
    return createSource({
      company: (row.company || row.organization || '').slice(0, 160), role: title.slice(0, 160),
      location: (row.location || row.locations || '').slice(0, 160), description: (row.description || '').slice(0, 4000),
      deadlineDate: row.deadline && dateMs(row.deadline) !== null ? row.deadline : null,
      url: url ? parsePublicUrl(url).href : '', source: 'csv', requiredSkills: split(row.required_skills),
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

function cosine(left: string[], right: string[]) {
  const a = new Set(left);
  const b = new Set(right);
  if (!a.size || !b.size) return null;
  return Array.from(a).filter((item) => b.has(item)).length / Math.sqrt(a.size * b.size);
}

export function listingEligibility(listing: ListingSource, profile: StudentProfile) {
  const failures: string[] = [];
  const unknown: string[] = [];
  const passed: string[] = [];
  const due = listing.deadlineDate ? dateMs(listing.deadlineDate) : null;
  const today = dateMs(new Date().toISOString().slice(0, 10))!;
  if (due === null) unknown.push('Deadline has not been verified.');
  else if (due < today) failures.push('The application deadline has passed.');
  else passed.push('The stated application deadline is open.');

  if (listing.eligibleYears.length) {
    if (!profile.graduationYear) unknown.push('Graduation year is missing from the profile.');
    else if (!listing.eligibleYears.includes(profile.graduationYear)) failures.push('Graduation year is outside the stated range.');
    else passed.push('Graduation year matches the stated range.');
  }

  if (listing.branches.length) {
    const branch = normalize(profile.branch || profile.degree);
    const required = listing.branches.map(normalize);
    if (!branch || /^(?:b\.?tech|b\.e\.?|bachelor|degree|b\.sc\.?)$/i.test(branch)) unknown.push('Degree discipline is missing from the profile.');
    else if (!required.some((item) => item && branch.includes(item))) failures.push('Degree discipline does not match the stated list.');
    else passed.push('Degree discipline matches the stated list.');
  }

  if (listing.minGpa !== undefined) {
    if (profile.gpa === undefined || listing.gpaScale === undefined || profile.gpaScale !== listing.gpaScale) {
      unknown.push('A GPA on the stated grading scale is unavailable.');
    } else if (profile.gpa < listing.minGpa) failures.push('GPA is below the stated minimum.');
    else passed.push('GPA meets the stated minimum.');
  }

  const days = due === null ? null : Math.ceil((due - today) / 86_400_000);
  return {
    status: (failures.length ? 'INELIGIBLE' : unknown.length ? 'UNKNOWN' : 'ELIGIBLE') as InternshipOpportunity['eligible'],
    reasons: [...failures, ...unknown, ...passed],
    deadline: days === null ? 'Deadline unverified' : days < 0 ? 'Closed' : days === 0 ? 'Closes today' : `${days} days left`,
  };
}

export function rankListings(
  profile: StudentProfile, sources: ListingSource[], upstreamScores?: Record<string, number | null>,
): InternshipOpportunity[] {
  const skillSet = new Set(unique(profile.skills));
  const locations = unique(profile.locationsPreference);
  const profileText = [profile.degree, ...profile.skills, ...profile.rolesPreference, ...(profile.projects || []), ...(profile.skillsPreference || []), ...(profile.customPreferences || [])].join(' ');

  const ranked = sources.map((listing): InternshipOpportunity => {
    const { status, reasons, deadline } = listingEligibility(listing, profile);
    const risk = riskReasons(listing);
    const required = Array.from(new Map(listing.requiredSkills.map((skill) => [normalize(skill), skill])).values()).filter(Boolean);
    const matched = required.filter((skill) => skillSet.has(normalize(skill)));
    const technical = required.length ? matched.length / required.length : null;
    const experience = upstreamScores && listing.id in upstreamScores ? upstreamScores[listing.id]
      : cosine(terms(profileText), terms(`${listing.role} ${listing.description} ${required.join(' ')}`));
    const location = locations.length && listing.location ? Number(locations.some((item) =>
      normalize(listing.location).includes(item) || item === 'bengaluru' && /bangalore/i.test(listing.location))) : null;
    const components = [[technical, .5], [experience, .3], [location, .2]] as const;
    const weight = components.reduce((sum, [score, value]) => sum + (score === null ? 0 : value), 0);
    const total = components.reduce((sum, [score, value]) => sum + (score ?? 0) * value, 0);
    const verified = trustedCatalog.get(listing.id)?.url === listing.url && risk.length === 0;

    return {
      id: listing.id, company: listing.company || 'Unverified employer', role: listing.role, location: listing.location || 'Unspecified',
      eligible: status, eligibilityReasons: reasons, scamSignal: risk.length > 0, scamReason: risk.join(' '),
      matchScore: weight ? Math.round(100 * total / weight) : 0,
      breakdown: { technical: Math.round((technical ?? 0) * 100), experience: Math.round((experience ?? 0) * 100), location: Math.round((location ?? 0) * 100) },
      matchedSkills: matched, missingSkills: required.filter((skill) => !skillSet.has(normalize(skill))),
      evidence: [
        technical === null ? 'Technical skills unavailable in listing.' : `${matched.length}/${required.length} stated skills matched.`,
        experience === null ? 'Experience evidence unavailable.' : upstreamScores && listing.id in upstreamScores ? 'Experience uses the configured Python semantic ranker.' : 'Experience uses cosine similarity over profile and role terms.',
        location === null ? 'Location factor unavailable.' : location ? 'Location matches a selected preference.' : 'Location differs from selected preferences.',
      ],
      deadline, deadlineDate: listing.deadlineDate, applyUrl: verified ? listing.url : '', portalVerified: verified,
      description: listing.description, source: listing.source,
    };
  });
  const order = { ELIGIBLE: 0, UNKNOWN: 1, INELIGIBLE: 2 } as const;
  return ranked.sort((a, b) => Number(a.scamSignal) - Number(b.scamSignal) || order[a.eligible] - order[b.eligible] || b.matchScore - a.matchScore);
}

export function mergeListings(sources: ListingSource[]) {
  return Array.from(new Map([...sources.filter((source) => source.source !== 'catalog'), ...catalog].map(
    (source) => [source.url || source.id, source],
  )).values());
}

export function buildPacket(profile: StudentProfile, listing: ListingSource, edits?: {
  tailoredBullets: string[]; coverLetter: string;
}): TailoredPacket {
  const preferred = new Set(unique(listing.requiredSkills));
  const skills = [...new Set(profile.skills)].sort((a, b) => Number(preferred.has(normalize(b))) - Number(preferred.has(normalize(a))));
  const projects = profile.projects?.filter((line) => line.trim()) ?? [];
  const bullets = [...projects, ...skills.map((skill) => `Skill: ${skill}`)].slice(0, 8);
  const letter = [
    'Dear Hiring Team,',
    `I am writing to express my interest in the ${listing.role} role.`,
    ...(profile.degree ? [`My education includes ${[profile.degree, profile.branch].filter(Boolean).join(' in ')}.`] : []),
    ...(skills.length ? [`My skills include ${skills.slice(0, 5).join(', ')}.`] : []),
    'Thank you for your consideration.', 'Sincerely,', profile.name,
  ].filter(Boolean);
  const result = edits ?? { tailoredBullets: bullets, coverLetter: letter.join('\n\n') };
  const evidence = new Set([...bullets, ...letter].map(normalize));
  const audit = [...result.tailoredBullets, ...result.coverLetter.split(/\n+/)].map(normalize).filter(Boolean)
    .filter((assertion) => !evidence.has(assertion));
  return { opportunityId: listing.id, ...result, profileFactsVerified: profile.resumeParsed && audit.length === 0, approved: false, audit };
}


export async function semanticScores(profile: StudentProfile, listings: ListingSource[]) {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (!configured) return undefined;
  try {
    const url = new URL('/api/portal/semantic', configured);
    // Send only data used by the ranker. Contact details and résumé files stay out of this request.
    const { degree, skills, rolesPreference, projects } = profile;
    const data = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile: { degree, skills, rolesPreference, projects },
        listings: listings.map(({ id, role, company, description, requiredSkills }) => ({ id, role, company, description, requiredSkills })) }),
      signal: AbortSignal.timeout(3500), redirect: 'error', cache: 'no-store',
    });
    if (!data.ok) return undefined;
    const parsed = z.object({ scores: z.record(z.string(), z.number().min(0).max(1).nullable()) }).safeParse(await data.json());
    return parsed.success ? parsed.data.scores : undefined;
  } catch {
    return undefined;
  }
}
