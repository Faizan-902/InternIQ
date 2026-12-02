/** Exercise the real built Next.js route with all external storage disabled. */
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import net from 'node:net';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';

const root = fileURLToPath(new URL('../', import.meta.url));
const probe = net.createServer();
await new Promise(resolve => probe.listen(0, '127.0.0.1', resolve));
const port = probe.address().port;
await new Promise(resolve => probe.close(resolve));
const secret = randomBytes(32).toString('hex');
const processHandle = spawn(process.execPath, [fileURLToPath(new URL('../node_modules/next/dist/bin/next', import.meta.url)), 'start', '--hostname', '127.0.0.1', '--port', String(port)], {
  cwd: root,
  env: { ...process.env, DATABASE_URL: '', INTERNIQ_BACKEND_URL: '', CRON_SECRET: secret },
  stdio: ['ignore', 'pipe', 'pipe'],
});
// Drain bounded startup logs without returning environment or auth material.
let log = '';
for (const stream of [processHandle.stdout, processHandle.stderr]) stream.on('data', chunk => { log = (log + chunk).slice(-16_000); });
const exited = new Promise(resolve => processHandle.once('exit', resolve));
try {
  const url = `http://127.0.0.1:${port}/api/internal/retention`;
  let response;
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline && processHandle.exitCode === null) {
    try { response = await fetch(url, { signal: AbortSignal.timeout(1000) }); if (response.status === 401) break; }
    catch { /* Await this exact process; do not create a second server. */ }
    await delay(100);
  }
  if (response?.status !== 401) throw new Error('Local built retention route did not become available');
  if (!response.headers.get('cache-control')?.includes('no-store')) throw new Error('Missing private response policy');
  await response.body?.cancel();
  const authorized = await fetch(url, { headers: { Authorization: `Bearer ${secret}` }, signal: AbortSignal.timeout(3000) });
  const body = await authorized.text();
  if (authorized.status !== 503 || body.includes(secret) || !body.includes('incomplete')) throw new Error('Missing configuration must fail without a success claim');
  const receipt = { observed_at: new Date().toISOString(), scope: 'Actual local production-build Next.js route, external database/backend disabled; not hosted scheduler or Neon acceptance',
    all_passed: true, checks: ['unauthenticated_cron_rejected_with_private_no_store', 'configured_secret_missing_backend_fails_closed_without_secret_leak'] };
  const output = new URL('../../docs/production-agent/evidence/session-retention-next-local.json', import.meta.url);
  await mkdir(new URL('.', output), { recursive: true });
  await writeFile(output, JSON.stringify(receipt, null, 2) + '\n');
  console.log(JSON.stringify({ all_passed: true, checks: receipt.checks.length, receipt: fileURLToPath(output) }));
} finally {
  if (processHandle.exitCode === null) {
    processHandle.kill('SIGTERM');
    await Promise.race([exited, delay(5000)]);
    if (processHandle.exitCode === null) { processHandle.kill('SIGKILL'); await exited; }
  }
  // Kept in process memory only; never persist a secret-bearing environment.
  log = '';
}
