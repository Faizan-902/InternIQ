import { lookup } from 'node:dns/promises';
import { request } from 'node:https';
import { BlockList, isIP } from 'node:net';
import type { LookupFunction } from 'node:net';
import { isPublicApplicationReference } from './applicationUrl';

export type HtmlProbeResult = { ok: true; status: number; finalUrl: string; text: string } | { ok: false; error: string };
type Address = { address: string; family: number };
type Dependencies = { lookup: (host: string, options: { all: true; verbatim: true }) => Promise<Address[]>; request: typeof request };
const denied = new BlockList();
for (const [address, prefix] of [
  ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8],
  ['169.254.0.0', 16], ['172.16.0.0', 12], ['192.0.0.0', 24], ['192.0.2.0', 24],
  ['192.88.99.0', 24], ['192.168.0.0', 16], ['198.18.0.0', 15], ['198.51.100.0', 24],
  ['203.0.113.0', 24], ['224.0.0.0', 4], ['240.0.0.0', 4],
] as const) denied.addSubnet(address, prefix, 'ipv4');
for (const [address, prefix] of [['2001::', 23], ['2001:db8::', 32], ['2002::', 16], ['3fff::', 20]] as const) {
  denied.addSubnet(address, prefix, 'ipv6');
}
const globalV6 = new BlockList();
globalV6.addSubnet('2000::', 3, 'ipv6');

export function isPublicAddress(address: string): boolean {
  const family = isIP(address);
  return family === 4 ? !denied.check(address, 'ipv4')
    : family === 6 && globalV6.check(address, 'ipv6') && !denied.check(address, 'ipv6');
}

/** Fixed-address lookup preserves original TLS SNI/certificate validation.
 * Node 22 contract: https://raw.githubusercontent.com/nodejs/node/v22.21.1/doc/api/https.md
 * Injected transports are for trusted tests only; no caller request can supply one.
 */
export function createPublicHtmlProbe(deps: Dependencies = { lookup, request }) {
  return async (value: string, timeoutMs: number, maxBytes: number): Promise<HtmlProbeResult> => {
    if (!Number.isInteger(timeoutMs) || timeoutMs <= 0 || timeoutMs > 10000 ||
        !Number.isInteger(maxBytes) || maxBytes <= 0 || maxBytes > 256000) return { ok: false, error: 'Invalid probe limits.' };
    const deadline = Date.now() + timeoutMs;
    const signal = AbortSignal.timeout(timeoutMs);
    let current = value;
    let totalBytes = 0;
    try {
      for (let hop = 0; hop <= 4; hop++) {
        if (!isPublicApplicationReference(current)) return { ok: false, error: 'Non-public HTTPS destination rejected.' };
        const url = new URL(current);
        const answers = await new Promise<Address[]>((resolve, reject) => {
          const abort = () => reject(new Error('Probe deadline exceeded.'));
          signal.addEventListener('abort', abort, { once: true });
          if (signal.aborted) { abort(); return; }
          deps.lookup(url.hostname, { all: true, verbatim: true }).then(resolve, reject)
            .finally(() => signal.removeEventListener('abort', abort));
        });
        if (!Array.isArray(answers) || !answers.length || answers.length > 32 || answers.some(answer => !isPublicAddress(answer.address))) {
          return { ok: false, error: 'DNS returned a blocked or unusable address.' };
        }
        const selected = answers[0];
        const pinnedLookup: LookupFunction = (_host, options, callback) => {
          if (options.all) callback(null, [{ address: selected.address, family: selected.family }]);
          else callback(null, selected.address, selected.family);
        };
        if (signal.aborted || Date.now() >= deadline) return { ok: false, error: 'Probe deadline exceeded.' };
        const result = await new Promise<{ status: number; location?: string; text: string }>((resolve, reject) => {
          const req = deps.request(url, {
            method: 'GET', agent: false, lookup: pinnedLookup, family: selected.family,
            servername: url.hostname, rejectUnauthorized: true,
            signal, maxHeaderSize: 16384, headers: { Accept: 'text/html,application/xhtml+xml,text/plain', 'Accept-Encoding': 'identity' },
          }, res => {
            const status = res.statusCode ?? 0;
            if ([301, 302, 303, 307, 308].includes(status)) {
              res.destroy(); resolve({ status, location: res.headers.location, text: '' }); return;
            }
            const mime = String(res.headers['content-type'] ?? '').split(';')[0].trim().toLowerCase();
            if (status !== 200 || !['text/html', 'application/xhtml+xml', 'text/plain'].includes(mime) ||
                res.headers['content-encoding'] && res.headers['content-encoding'] !== 'identity') {
              res.destroy(); reject(new Error('Unsupported response.')); return;
            }
            if (Number(res.headers['content-length']) > maxBytes - totalBytes) {
              res.destroy(); reject(new Error('Response exceeded byte limit.')); return;
            }
            const chunks: Buffer[] = [];
            res.on('data', (chunk: Buffer) => {
              totalBytes += chunk.length;
              if (totalBytes > maxBytes) { res.destroy(); reject(new Error('Response exceeded byte limit.')); }
              else chunks.push(Buffer.from(chunk));
            });
            res.once('error', reject);
            res.once('aborted', () => reject(new Error('Response interrupted.')));
            res.once('end', () => resolve({ status, text: Buffer.concat(chunks).toString('utf8') }));
          });
          req.once('error', reject);
          req.end();
        });
        if (result.status === 200) return { ok: true, status: 200, finalUrl: current, text: result.text };
        if (!result.location || hop === 4) return { ok: false, error: 'Redirect limit or missing Location header.' };
        current = new URL(result.location, current).toString();
      }
    } catch { return { ok: false, error: 'Public HTTPS probe failed or exceeded its limits.' }; }
    return { ok: false, error: 'Redirect limit reached.' };
  };
}

export const probePublicHtml = createPublicHtmlProbe();
