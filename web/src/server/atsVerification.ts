import { z } from 'zod';
import { isPublicApplicationReference } from './applicationUrl';

type Provider = 'greenhouse' | 'lever';
type Reference = { provider: Provider; tenant: string; recordId: string; api: string };
export type AtsFetchResult = { ok: true; data: unknown } | { ok: false; status: number; rateLimited: boolean; error: string };
type FetchJob = (url: string, timeoutMs: number, maxBytes: number) => Promise<AtsFetchResult>;

// Read-only endpoints and identifiers documented at:
// https://docs.greenhouse.io/job-board.html#retrieve-a-job
// https://github.com/lever/postings-api#get-a-specific-job-posting
export function resolveAtsReference(value: string): Reference | undefined {
  if (!isPublicApplicationReference(value)) return undefined;
  const url = new URL(value);
  const parts = url.pathname.split('/').filter(Boolean);
  const [tenant, second, third] = parts;
  if (!tenant || !/^[a-zA-Z0-9_-]{1,80}$/.test(tenant)) return undefined;
  if (['boards.greenhouse.io', 'job-boards.greenhouse.io'].includes(url.hostname) && parts.length === 3 && second === 'jobs' && /^\d{1,20}$/.test(third)) {
    return { provider: 'greenhouse', tenant, recordId: third,
      api: `https://boards-api.greenhouse.io/v1/boards/${tenant}/jobs/${third}` };
  }
  if (['jobs.lever.co', 'jobs.eu.lever.co'].includes(url.hostname) && (parts.length === 2 || parts.length === 3 && third === 'apply') && /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(second)) {
    const host = url.hostname === 'jobs.eu.lever.co' ? 'api.eu.lever.co' : 'api.lever.co';
    return { provider: 'lever', tenant, recordId: second,
      api: `https://${host}/v0/postings/${tenant}/${second}?mode=json` };
  }
  return undefined;
}

const jobSchema = z.object({
  id: z.union([z.string().max(80), z.number().int().nonnegative()]),
  title: z.string().max(4000).optional(), text: z.string().max(4000).optional(),
  company_name: z.string().max(4000).optional(),
  absolute_url: z.string().max(4000).optional(), hostedUrl: z.string().max(4000).optional(),
  content: z.string().optional(), description: z.string().optional(), descriptionPlain: z.string().optional(),
  location: z.object({ name: z.string().optional() }).optional(),
  categories: z.object({ location: z.string().optional() }).optional(),
});

export type VerifiedAtsJob = {
  source: Provider; sourceRecordId: string; canonicalUrl: string; retrievedAt: string;
  role: string; company: string; location: string; description: string;
};
export type AtsInspection = {
  status: 'active' | 'unknown'; checkedAt: string; reason: string;
  provider?: Provider; sourceRecordId?: string; canonicalUrl?: string;
  httpStatus?: number; employerIdentityVerified: false;
  job?: VerifiedAtsJob;
};

const text = (value: string) => value.replace(/<\/?[^>]{1,400}>/g, ' ').replace(/\s+/g, ' ').trim();

export async function inspectAtsListing(value: string, fetchJob: FetchJob): Promise<AtsInspection> {
  const checkedAt = new Date().toISOString();
  const reference = resolveAtsReference(value);
  const base = { status: 'unknown' as const, checkedAt, employerIdentityVerified: false as const };
  if (!reference) return { ...base, reason: 'No supported, public HTTPS ATS posting reference was supplied. Live availability remains unverified.' };
  const evidence = { ...base, provider: reference.provider, sourceRecordId: reference.recordId };
  let response: AtsFetchResult;
  try { response = await fetchJob(reference.api, 3500, 256_000); }
  catch { return { ...evidence, reason: 'ATS lookup failed. Live availability remains unknown; no closure was inferred.' }; }
  if (!response.ok) {
    const reason = response.rateLimited ? 'ATS lookup was rate limited.'
      : response.status === 404 || response.status === 410 ? 'The ATS did not return this posting at the supplied address; the closure reason is unverified.'
        : 'ATS lookup was unavailable or invalid.';
    return { ...evidence, httpStatus: response.status, reason: `${reason} Live availability remains unknown.` };
  }
  const parsed = jobSchema.safeParse(response.data);
  if (!parsed.success || String(parsed.data.id).toLowerCase() !== reference.recordId.toLowerCase()) {
    return { ...evidence, reason: 'ATS response did not contain the matching posting ID. Live availability remains unknown.' };
  }
  const job = parsed.data;
  const role = text(reference.provider === 'greenhouse' ? job.title ?? '' : job.text ?? '');
  const canonicalUrl = reference.provider === 'greenhouse' ? job.absolute_url : job.hostedUrl;
  if (!role || !isPublicApplicationReference(canonicalUrl)) {
    return { ...evidence, reason: 'ATS response lacked a title or safe source-returned HTTPS posting link. Live availability remains unknown.' };
  }
  const returned = resolveAtsReference(canonicalUrl);
  // Lever documents hostedUrl on its regional ATS. Greenhouse may supply a custom
  // employer careers URL; it is source provenance, not verified domain ownership.
  if (reference.provider === 'lever' && (!returned || new URL(canonicalUrl).hostname !== new URL(value).hostname) ||
      returned && (returned.provider !== reference.provider || returned.tenant !== reference.tenant || returned.recordId.toLowerCase() !== reference.recordId.toLowerCase())) {
    return { ...evidence, reason: 'Source-returned posting link did not match the requested ATS record. Live availability remains unknown.' };
  }
  const verified: VerifiedAtsJob = {
    source: reference.provider, sourceRecordId: reference.recordId, canonicalUrl, retrievedAt: checkedAt,
    role: role.slice(0, 160), company: text(job.company_name ?? reference.tenant).slice(0, 160),
    location: text(job.location?.name ?? job.categories?.location ?? '').slice(0, 160),
    description: text(job.descriptionPlain ?? job.content ?? job.description ?? '').slice(0, 4000),
  };
  return { ...evidence, status: 'active', httpStatus: 200, canonicalUrl, job: verified,
    reason: `Matching ${reference.provider} posting ${reference.recordId} was publicly returned at this check. Employer identity, custom-domain ownership and future availability are not guaranteed.` };
}
