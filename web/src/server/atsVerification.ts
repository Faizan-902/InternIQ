import { z } from 'zod';
import { isAggregatorHost, isPublicApplicationReference, stripTrackingParams } from './applicationUrl';

type Provider = 'greenhouse' | 'lever';
type Reference = { provider: Provider; tenant: string; recordId: string; api: string; customHost?: string };
export type AtsFetchResult = { ok: true; data: unknown } | { ok: false; status: number; rateLimited: boolean; error: string };
type FetchJob = (url: string, timeoutMs: number, maxBytes: number) => Promise<AtsFetchResult>;
export type HtmlProbeResult = { ok: true; status: number; finalUrl: string; text: string } | { ok: false; error: string };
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
  source: Provider; sourceRecordId: string; canonicalUrl: string; retrievedAt: string;
  role: string; company: string; location: string; description: string;
};
export type AtsInspection = {
  status: 'active' | 'unknown'; checkedAt: string; reason: string;
  provider?: Provider; sourceRecordId?: string; canonicalUrl?: string;
  resolvedOriginalUrl?: string;
  httpStatus?: number; employerIdentityVerified: boolean;
  domainVerificationEvidence?: string[];
  job?: VerifiedAtsJob;
};

const text = (value: string) => value.replace(/<\/?[^>]{1,400}>/g, ' ').replace(/\s+/g, ' ').trim();

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function hasTwoWayGreenhouseBinding(probe: HtmlProbeResult, tenant: string, recordId: string): boolean {
  if (!probe.ok || probe.status !== 200) return false;
  const t = escapeRegExp(tenant);
  const r = escapeRegExp(recordId);
  return (
    new RegExp(`greenhouse\\.io/(?:embed/job_board\\?[^"'\\s]*for=${t}|${t}/jobs/${r})`, 'i').test(probe.text)
    || new RegExp(`boards-api\\.greenhouse\\.io/v1/boards/${t}`, 'i').test(probe.text)
    || new RegExp(`gh_jid=${r}`, 'i').test(probe.text)
    || new RegExp(`greenhouse\\.io/${t}/jobs/${r}`, 'i').test(probe.finalUrl)
  );
}

export async function probePublicHtml(url: string, timeoutMs: number, maxBytes: number): Promise<HtmlProbeResult> {
  let current = url;
  for (let hop = 0; hop <= 4; hop++) {
    if (!isPublicApplicationReference(current)) return { ok: false, error: 'Non-public HTTPS redirect target rejected.' };
    try {
      const response = await fetch(current, {
        signal: AbortSignal.timeout(timeoutMs),
        redirect: 'manual',
        headers: { Accept: 'text/html,application/xhtml+xml,text/plain' },
        cache: 'no-store',
      });
      if (response.status >= 300 && response.status < 400) {
        const loc = response.headers.get('location');
        await response.body?.cancel().catch(() => {});
        if (!loc || hop === 4) return { ok: false, error: 'Redirect limit or missing Location header.' };
        current = new URL(loc, current).toString();
        continue;
      }
      if (!response.ok || !response.body) {
        await response.body?.cancel().catch(() => {});
        return { ok: false, error: `HTTP ${response.status}` };
      }
      const reader = response.body.getReader();
      let bytes = 0;
      const decoder = new TextDecoder();
      let out = '';
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          bytes += value.byteLength;
          if (bytes > maxBytes) return { ok: false, error: 'Custom domain probe response exceeded limit.' };
          out += decoder.decode(value, { stream: true });
        }
        return { ok: true, status: response.status, finalUrl: current, text: out + decoder.decode() };
      } finally {
        await reader.cancel().catch(() => {});
      }
    } catch {
      return { ok: false, error: 'Custom domain fetch failed.' };
    }
  }
  return { ok: false, error: 'Redirect limit reached.' };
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
    return { resolvedUrl: clean, isAggregator: false, verifiedOriginal: true, reason: 'Direct non-aggregator HTTPS reference.' };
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
  return { resolvedUrl: finalClean, isAggregator: true, verifiedOriginal: true, reason: `Resolved aggregator redirect to '${finalHost}'.` };
}

export async function inspectAtsListing(
  value: string,
  fetchJob: FetchJob,
  options?: { fetchHtml?: FetchHtml; tenantHint?: string; customDomains?: Record<string, string> },
): Promise<AtsInspection> {
  const checkedAt = new Date().toISOString();
  let targetUrl = value;
  const domainEvidence: string[] = [];
  let reference = resolveAtsReference(targetUrl, options);
  if (!reference && isPublicApplicationReference(targetUrl) && isAggregatorHost(new URL(targetUrl).hostname)) {
    const resolved = await resolveAggregatorToOriginalUrl(targetUrl, options?.fetchHtml);
    if (resolved.verifiedOriginal) {
      targetUrl = resolved.resolvedUrl;
      domainEvidence.push(resolved.reason);
      reference = resolveAtsReference(targetUrl, options);
    }
  }
  const base = {
    status: 'unknown' as const,
    checkedAt,
    employerIdentityVerified: false,
    ...(domainEvidence.length ? { resolvedOriginalUrl: targetUrl, domainVerificationEvidence: domainEvidence } : {}),
  };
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
  const canonicalHost = new URL(canonicalUrl).hostname.toLowerCase().replace(/\.$/, '');
  const returned = resolveAtsReference(canonicalUrl, {
    tenantHint: reference.tenant,
    customDomains: {
      ...customGreenhouseDomains(options?.customDomains),
      ...(reference.provider === 'greenhouse' && reference.customHost ? { [canonicalHost]: reference.tenant } : {}),
    },
  });
  let employerIdentityVerified = false;
  if (!returned) {
    if (reference.provider === 'greenhouse' && options?.fetchHtml) {
      const probe = await options.fetchHtml(canonicalUrl, 3500, 256_000);
      if (hasTwoWayGreenhouseBinding(probe, reference.tenant, reference.recordId)) {
        employerIdentityVerified = true;
        domainEvidence.push(`Verified two-way custom Greenhouse binding on '${canonicalHost}' for tenant '${reference.tenant}'.`);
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
    if (hasTwoWayGreenhouseBinding(probe, reference.tenant, reference.recordId)) {
      employerIdentityVerified = true;
      domainEvidence.push(`Verified two-way custom Greenhouse binding on '${canonicalHost}' for tenant '${reference.tenant}'.`);
    } else {
      domainEvidence.push(`Custom domain '${canonicalHost}' probe did not verify binding to tenant '${reference.tenant}'.`);
    }
  }
  const verified: VerifiedAtsJob = {
    source: reference.provider, sourceRecordId: reference.recordId, canonicalUrl, retrievedAt: checkedAt,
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
    ...(domainEvidence.length ? { domainVerificationEvidence: domainEvidence } : {}),
    job: verified,
    reason: employerIdentityVerified
      ? `Matching ${reference.provider} posting ${reference.recordId} and two-way custom employer domain '${canonicalHost}' verified.`
      : `Matching ${reference.provider} posting ${reference.recordId} was publicly returned at this check. Employer identity, custom-domain ownership and future availability are not guaranteed.`,
  };
}
