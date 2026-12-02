import { isIP } from 'node:net';

const AGGREGATOR_HOSTS = new Set([
  'adzuna.com', 'adzuna.co.uk', 'adzuna.in', 'adzuna.de', 'adzuna.ca', 'adzuna.com.au',
  'remotive.com', 'simplify.jobs', 'arbeitnow.com', 'indeed.com', 'jooble.org',
]);

const TRACKING_PARAMS = new Set([
  'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
  'fbclid', 'gclid', 'mc_cid', 'mc_eid', 'ref', 'referrer',
]);

/** Source-returned references only. Fetch-time DNS/redirect and employer checks remain separate. */
export function isPublicApplicationReference(value: unknown): value is string {
  if (typeof value !== 'string' || value.length > 4000 || /[\x00-\x20]/.test(value)) return false;
  try {
    const parsed = new URL(value);
    const host = parsed.hostname.toLowerCase().replace(/\.$/, '');
    return parsed.protocol === 'https:' && !parsed.username && !parsed.password && !parsed.port && host.includes('.') &&
      !isIP(host.replace(/^\[|\]$/g, '')) && !/\.(localhost|local|internal|test|invalid)$/.test(host);
  } catch { return false; }
}

export function isAggregatorHost(hostname: string): boolean {
  const clean = hostname.toLowerCase().trim().replace(/\.$/, '').replace(/^www\./, '');
  if (!clean) return false;
  if (AGGREGATOR_HOSTS.has(clean)) return true;
  for (const agg of AGGREGATOR_HOSTS) {
    if (clean.endsWith(`.${agg}`)) return true;
  }
  return false;
}

export function stripTrackingParams(url: string): string {
  if (!isPublicApplicationReference(url)) return url;
  const parsed = new URL(url);
  for (const key of Array.from(parsed.searchParams.keys())) {
    if (TRACKING_PARAMS.has(key.toLowerCase())) parsed.searchParams.delete(key);
  }
  return parsed.toString();
}
