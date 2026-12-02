import { isIP } from 'node:net';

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
