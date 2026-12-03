import { z } from 'zod';
import { isAggregatorHost, isPublicApplicationReference, stripTrackingParams } from './applicationUrl';
import { probePublicHtml } from './publicHtml';
import type { HtmlProbeResult } from './publicHtml';
export { probePublicHtml } from './publicHtml';

type Provider = 'greenhouse' | 'lever';
type Reference = { provider: Provider; tenant: string; recordId: string; api: string; customHost?: string };
export type AtsFetchResult = { ok: true; data: unknown } | { ok: false; status: number; rateLimited: boolean; error: string };
type FetchJob = (url: string, timeoutMs: number, maxBytes: number) => Promise<AtsFetchResult>;
type FetchHtml = (url: string, timeoutMs: number, maxBytes: number) => Promise<HtmlProbeResult>;

function customGreenhouseDomains(override?: Record<string, string>): Record<string, string> {
  if (override) return override;
  const raw = process.env.INTERNIQ_GREENHOUSE_CUSTOM_DOMAINS?.trim() || '';
  const map: Record<string, string> = {};
  for (const entry of raw.split(',')) {
    const idx = entry.indexOf('=');
    if (idx <= 0) continue;
    const host = entry.slice(0, idx).trim().toLowerCase().replace(/^\./, '');
    const tenant = entry.slice(idx + 1).trim();
    if (host && /^[a-zA-Z0-9_-]{1,80}$/.test(tenant)) map[host] = tenant;
  }
  return map;
}

// Read-only endpoints and identifiers documented at:
// https://docs.greenhouse.io/job-board.html#retrieve-a-job
// https://github.com/lever/postings-api#get-a-specific-job-posting
export function resolveAtsReference(
  value: string,
  options?: { tenantHint?: string; customDomains?: Record<string, string> },
): Reference | undefined {
  if (!isPublicApplicationReference(value)) return undefined;
  const url = new URL(value);
  const host = url.hostname.toLowerCase().replace(/\.$/, '');
  const parts = url.pathname.split('/').filter(Boolean);
  const [tenant, second, third] = parts;
  if (['boards.greenhouse.io', 'job-boards.greenhouse.io'].includes(host)) {
    if (!tenant || !/^[a-zA-Z0-9_-]{1,80}$/.test(tenant)) return undefined;
    if (parts.length === 3 && second === 'jobs' && /^\d{1,20}$/.test(third)) {
      return {
        provider: 'greenhouse',
        tenant,
        recordId: third,
        api: `https://boards-api.greenhouse.io/v1/boards/${tenant}/jobs/${third}`,
      };
    }
    return undefined;
  }
  if (['jobs.lever.co', 'jobs.eu.lever.co'].includes(host)) {
    if (!tenant || !/^[a-zA-Z0-9_-]{1,80}$/.test(tenant)) return undefined;
    if ((parts.length === 2 || (parts.length === 3 && third === 'apply')) && /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(second)) {
      const apiHost = host === 'jobs.eu.lever.co' ? 'api.eu.lever.co' : 'api.lever.co';
      return {
        provider: 'lever',
        tenant,
        recordId: second,
        api: `https://${apiHost}/v0/postings/${tenant}/${second}?mode=json`,
      };
    }
    return undefined;
  }
  const ghJid = url.searchParams.get('gh_jid')?.trim() || '';
  if (/^\d{1,20}$/.test(ghJid)) {
    const domains = customGreenhouseDomains(options?.customDomains);
    const mappedTenant = domains[host] || options?.tenantHint;
    if (mappedTenant && /^[a-zA-Z0-9_-]{1,80}$/.test(mappedTenant)) {
      return {
        provider: 'greenhouse',
        tenant: mappedTenant,
        recordId: ghJid,
        api: `https://boards-api.greenhouse.io/v1/boards/${mappedTenant}/jobs/${ghJid}`,
        customHost: host,
      };
    }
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
  source: Provider; sourceTarget: string; sourceRecordId: string; canonicalUrl: string; retrievedAt: string;
  role: string; company: string; location: string; description: string;
};
export type AtsInspection = {
  status: 'active' | 'unknown'; checkedAt: string; reason: string;
  provider?: Provider; sourceRecordId?: string; canonicalUrl?: string;
  resolvedOriginalUrl?: string;
  httpStatus?: number; employerIdentityVerified: false;
  domainVerificationEvidence?: string[];
  domainBindingVerified?: boolean;
  job?: VerifiedAtsJob;
};

const text = (value: string) => value.replace(/<\/?[^>]{1,400}>/g, ' ').replace(/\s+/g, ' ').trim();

/** A public page backlink corroborates an ATS association, never employer identity. */
function hasTwoWayGreenhouseBinding(probe: HtmlProbeResult, tenant: string, recordId: string, expectedUrl: string): boolean {
  if (!probe.ok || probe.status !== 200 || !isPublicApplicationReference(probe.finalUrl) ||
      new URL(probe.finalUrl).origin !== new URL(expectedUrl).origin) return false;
  const tags = probe.text.match(/<(?:a|iframe|script|link)\b[^>]{0,8000}>/gi) ?? [];
  for (const tag of tags) {
    const attrs = tag.matchAll(/\b(?:src|href)\s*=\s*(?:"([^"]*)"|'([^']*)')/gi);
    for (const attr of attrs) {
      try {
        const link = new URL((attr[1] ?? attr[2]).replace(/&amp;|&#38;|&#x26;/gi, '&'), probe.finalUrl);
        if (link.protocol !== 'https:' || link.username || link.password || link.port) continue;
        if (['boards.greenhouse.io', 'job-boards.greenhouse.io'].includes(link.hostname)) {
          if (link.pathname === `/${tenant}/jobs/${recordId}` ||
              link.pathname === '/embed/job_app' && link.searchParams.get('for') === tenant && link.searchParams.get('token') === recordId) return true;
        }
        if (link.hostname === 'boards-api.greenhouse.io' && link.pathname === `/v1/boards/${tenant}/jobs/${recordId}`) return true;
      } catch { /* Malformed attributes cannot corroborate a posting. */ }
    }
  }
  return false;
}

export async function resolveAggregatorToOriginalUrl(
  value: string,
  fetchHtml: FetchHtml = probePublicHtml,
): Promise<{ resolvedUrl: string; isAggregator: boolean; verifiedOriginal: boolean; reason: string }> {
  const clean = stripTrackingParams(value);
  if (!isPublicApplicationReference(clean)) {
    return { resolvedUrl: value, isAggregator: false, verifiedOriginal: false, reason: 'Invalid public HTTPS URL.' };
  }
  const host = new URL(clean).hostname.toLowerCase().replace(/\.$/, '');
  if (!isAggregatorHost(host)) {
    return { resolvedUrl: clean, isAggregator: false, verifiedOriginal: Boolean(resolveAtsReference(clean)), reason: 'Direct non-aggregator candidate; original employer identity is unverified.' };
  }
  const probe = await fetchHtml(clean, 3500, 128_000);
  if (!probe.ok) {
    return { resolvedUrl: clean, isAggregator: true, verifiedOriginal: false, reason: `Aggregator resolution failed: ${probe.error}` };
  }
  const finalClean = stripTrackingParams(probe.finalUrl);
  const finalHost = new URL(finalClean).hostname.toLowerCase().replace(/\.$/, '');
  if (isAggregatorHost(finalHost)) {
    return { resolvedUrl: finalClean, isAggregator: true, verifiedOriginal: false, reason: `URL remained on aggregator host '${finalHost}'.` };
  }
  return { resolvedUrl: finalClean, isAggregator: true, verifiedOriginal: Boolean(resolveAtsReference(finalClean)), reason: `Resolved candidate redirect to '${finalHost}'.` };
}

export async function inspectAtsListing(
  value: string,
  fetchJob: FetchJob,
  options?: { fetchHtml?: FetchHtml; tenantHint?: string; customDomains?: Record<string, string>; source?: string; sourceTarget?: string; sourceRecordId?: string },
): Promise<AtsInspection> {
  const checkedAt = new Date().toISOString();
  let targetUrl = value;
  const domainEvidence: string[] = [];
  let reference = resolveAtsReference(targetUrl, options);
  if (!reference && isPublicApplicationReference(targetUrl) && isAggregatorHost(new URL(targetUrl).hostname)) {
    const authorized = (process.env.INTERNIQ_AUTHORIZED_REDIRECT_PROVIDERS ?? '').split(',').map(value => value.trim());
    const host = new URL(targetUrl).hostname;
    const permitted = options?.source === 'adzuna' && authorized.includes('adzuna') && /(^|\.)adzuna\.(?:in|com|co\.uk|de|ca|com\.au)$/.test(host) ||
      options?.source === 'remotive' && authorized.includes('remotive') && /(^|\.)remotive\.com$/.test(host);
    if (!permitted) return { status: 'unknown', checkedAt, employerIdentityVerified: false,
      reason: 'Aggregator resolution requires an operator-authorized provider; no page was fetched.' };
    const resolved = await resolveAggregatorToOriginalUrl(targetUrl, options?.fetchHtml);
    if (isPublicApplicationReference(resolved.resolvedUrl) && !isAggregatorHost(new URL(resolved.resolvedUrl).hostname)) {
      targetUrl = resolved.resolvedUrl;
      domainEvidence.push(resolved.reason);
      reference = resolveAtsReference(targetUrl, options);
    }
  }
  const context = options;
  let explicitSourceBinding = false;
  if (!reference && context?.source === 'greenhouse' && /^[a-zA-Z0-9_-]{1,80}$/.test(context.sourceTarget ?? '') && /^\d{1,20}$/.test(context.sourceRecordId ?? '') && isPublicApplicationReference(targetUrl)) {
    reference = { provider: 'greenhouse', tenant: context.sourceTarget!, recordId: context.sourceRecordId!,
      api: `https://boards-api.greenhouse.io/v1/boards/${context.sourceTarget}/jobs/${context.sourceRecordId}` };
    explicitSourceBinding = true;
  }
  const base = {
    status: 'unknown' as const,
    checkedAt,
    employerIdentityVerified: false as const,
    ...(domainEvidence.length ? { resolvedOriginalUrl: targetUrl, domainVerificationEvidence: domainEvidence } : {}),
  };
  if (!reference) return { ...base, reason: 'No supported, public HTTPS ATS posting reference was supplied. Live availability remains unverified.' };
  if (context?.sourceTarget && context.sourceTarget !== reference.tenant ||
      context && ['greenhouse', 'lever'].includes(context.source ?? '') && (context.source !== reference.provider || context.sourceRecordId && context.sourceRecordId.toLowerCase() !== reference.recordId.toLowerCase())) {
    return { ...base, reason: 'Source context does not match the requested ATS reference. Live availability remains unknown.' };
  }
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
  const canonicalHost = new URL(canonicalUrl).hostname.toLowerCase().replace(/\.$/, '');
  if ((explicitSourceBinding || reference.customHost) && canonicalUrl !== targetUrl) {
    return { ...evidence, reason: 'Source-returned application URL differs from the saved custom URL. Refresh discovery and review the new link.' };
  }
  const returned = explicitSourceBinding ? reference : resolveAtsReference(canonicalUrl, {
    tenantHint: reference.tenant,
    customDomains: {
      ...customGreenhouseDomains(options?.customDomains),
      ...(reference.provider === 'greenhouse' && reference.customHost ? { [canonicalHost]: reference.tenant } : {}),
    },
  });
  const employerIdentityVerified = false;
  let domainBindingVerified = false;
  if (!returned) {
    if (reference.provider === 'greenhouse' && options?.fetchHtml) {
      const probe = await options.fetchHtml(canonicalUrl, 3500, 256_000);
      if (hasTwoWayGreenhouseBinding(probe, reference.tenant, reference.recordId, canonicalUrl)) {
        domainBindingVerified = true;
        domainEvidence.push(`Corroborated public posting backlink on '${canonicalHost}' for tenant '${reference.tenant}'.`);
      } else {
        return { ...evidence, reason: 'Custom application domain could not be positively bound to the Greenhouse posting. Live availability remains unknown.' };
      }
    } else if (reference.provider === 'lever') {
      return { ...evidence, reason: 'Source-returned posting link did not match the requested Lever ATS record. Live availability remains unknown.' };
    }
  } else if (
    (reference.provider === 'lever' && new URL(canonicalUrl).hostname !== new URL(targetUrl).hostname) ||
    returned.provider !== reference.provider ||
    returned.tenant !== reference.tenant ||
    returned.recordId.toLowerCase() !== reference.recordId.toLowerCase()
  ) {
    return { ...evidence, reason: 'Source-returned posting link did not match the requested ATS record. Live availability remains unknown.' };
  } else if (reference.provider === 'greenhouse' && returned.customHost && options?.fetchHtml) {
    const probe = await options.fetchHtml(canonicalUrl, 3500, 256_000);
    if (hasTwoWayGreenhouseBinding(probe, reference.tenant, reference.recordId, canonicalUrl)) {
      domainBindingVerified = true;
      domainEvidence.push(`Corroborated public posting backlink on '${canonicalHost}' for tenant '${reference.tenant}'.`);
    } else {
      domainEvidence.push(`Custom domain '${canonicalHost}' probe did not verify binding to tenant '${reference.tenant}'.`);
    }
  }
  const verified: VerifiedAtsJob = {
    source: reference.provider, sourceTarget: reference.tenant, sourceRecordId: reference.recordId, canonicalUrl, retrievedAt: checkedAt,
    role: role.slice(0, 160), company: text(job.company_name ?? reference.tenant).slice(0, 160),
    location: text(job.location?.name ?? job.categories?.location ?? '').slice(0, 160),
    description: text(job.descriptionPlain ?? job.content ?? job.description ?? '').slice(0, 4000),
  };
  return {
    ...evidence,
    status: 'active',
    httpStatus: 200,
    canonicalUrl,
    employerIdentityVerified,
    domainBindingVerified,
    ...(domainEvidence.length ? { domainVerificationEvidence: domainEvidence } : {}),
    job: verified,
    reason: domainBindingVerified
      ? `Matching ${reference.provider} posting ${reference.recordId} and public careers-page backlink corroborated. Employer identity and domain ownership remain unverified.`
      : `Matching ${reference.provider} posting ${reference.recordId} was publicly returned at this check. Employer identity, custom-domain ownership and future availability are not guaranteed.`,
  };
}
