/** Test-process preload only: route the synthetic Neon hostname to real local PG. */
const bridge = process.env.INTERNIQ_TEST_SQL_BRIDGE;
if (!bridge?.startsWith('http://127.0.0.1:') || !process.env.DATABASE_URL?.includes('@ep-test.interniq.invalid/')) {
  throw new Error('Disposable SQL transport requires its exact synthetic database identity');
}
const original = globalThis.fetch;
globalThis.fetch = (input, init) => {
  const url = typeof input === 'string' || input instanceof URL ? new URL(input) : new URL(input.url);
  if (url.hostname.endsWith('.interniq.invalid')) return original(`${bridge}/sql`, init);
  if (process.env.INTERNIQ_TEST_ATS_FIXTURE === '1' && url.hostname === 'boards-api.greenhouse.io') {
    const fixture = url.pathname.match(/^\/v1\/boards\/interniq_test_fixture\/jobs\/(\d+)$/);
    if (fixture) return original(`${bridge}/ats/${fixture[1]}`, init);
  }
  return original(input, init);
};
