import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { readFile } from 'node:fs/promises';
import { Readable } from 'node:stream';
import { test } from 'node:test';
import ts from 'typescript';

const compile = source => ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const data = source => `data:text/javascript;base64,${Buffer.from(source).toString('base64')}`;
const helper = data(compile(await readFile(new URL('../../src/server/applicationUrl.ts', import.meta.url), 'utf8')));
const source = compile(await readFile(new URL('../../src/server/publicHtml.ts', import.meta.url), 'utf8')).replace("'./applicationUrl'", JSON.stringify(helper));
const { createPublicHtmlProbe, isPublicAddress } = await import(data(source));
const url = 'https://careers.example.com/job';
const address = { address: '93.184.216.34', family: 4 };

function fixture({ answers = [address], responses = [{}], dns } = {}) {
  const requests = [], lookups = [];
  const probe = createPublicHtmlProbe({
    lookup: async host => { lookups.push(host); return dns ? dns() : answers; },
    request: (target, options, callback) => {
      requests.push({ target, options });
      const response = responses[requests.length - 1] ?? {};
      const req = new EventEmitter();
      req.end = () => queueMicrotask(() => {
        const res = Readable.from(response.chunks ?? [Buffer.from('<html>Fixture</html>')]);
        res.statusCode = response.status ?? 200;
        res.headers = { 'content-type': 'text/html', ...response.headers };
        callback(res);
      });
      return req;
    },
  });
  return { probe, requests, lookups };
}

test('special-use IPv4, IPv6 and mapped addresses are blocked', () => {
  for (const ip of ['127.0.0.1', '10.1.1.1', '100.64.0.1', '169.254.169.254', '172.16.0.1',
    '192.168.0.1', '192.0.2.1', '198.18.0.1', '224.0.0.1', '255.255.255.255', '::1',
    'fc00::1', 'fe80::1', '::ffff:127.0.0.1', '2001:db8::1', '2002:7f00:1::', '3fff::1', 'not-an-ip']) assert.equal(isPublicAddress(ip), false, ip);
  assert.equal(isPublicAddress(address.address), true);
  assert.equal(isPublicAddress('2606:4700:4700::1111'), true);
});

test('all DNS answers must be public before any request', async () => {
  for (const answers of [[], [{ address: '127.0.0.1', family: 4 }], [address, { address: 'fd00::1', family: 6 }]]) {
    const f = fixture({ answers });
    assert.equal((await f.probe(url, 500, 1000)).ok, false);
    assert.equal(f.requests.length, 0);
  }
});

test('validated address is pinned without a second DNS lookup; TLS uses original hostname', async () => {
  const f = fixture();
  assert.equal((await f.probe(url, 500, 1000)).ok, true);
  const { options } = f.requests[0];
  assert.equal(options.servername, 'careers.example.com');
  assert.equal(options.rejectUnauthorized, true);
  assert.equal(options.agent, false);
  options.lookup('careers.example.com', {}, (error, ip, family) => {
    assert.equal(error, null); assert.equal(ip, address.address); assert.equal(family, 4);
  });
  options.lookup('careers.example.com', { all: true }, (error, answers) => assert.deepEqual(answers, [address]));
  assert.equal(f.lookups.length, 1);
  assert.equal(options.headers.Authorization, undefined);
  assert.equal(options.headers.Cookie, undefined);
});

test('redirects revalidate DNS and private or credentialled destinations never get fetched', async () => {
  const f = fixture({ responses: [{ status: 302, headers: { location: 'https://metadata.example.com/token' } }],
    dns: (() => { let n = 0; return () => ++n === 1 ? [address] : [{ address: '169.254.169.254', family: 4 }]; })() });
  assert.equal((await f.probe(url, 500, 1000)).ok, false);
  assert.equal(f.requests.length, 1);
  const other = fixture({ responses: [{ status: 302, headers: { location: 'https://user:pass@example.com/' } }] });
  assert.equal((await other.probe(url, 500, 1000)).ok, false);
  assert.equal(other.requests.length, 1);
});

test('redirect count, byte and MIME limits fail closed', async () => {
  const redirect = fixture({ responses: Array.from({ length: 5 }, () => ({ status: 302, headers: { location: '/again' } })) });
  assert.equal((await redirect.probe(url, 500, 1000)).ok, false);
  assert.equal(redirect.requests.length, 5);
  for (const response of [{ headers: { 'content-length': '2000' } }, { chunks: [Buffer.alloc(1001)] },
    { headers: { 'content-type': 'application/octet-stream' } }, { headers: { 'content-encoding': 'gzip' } }]) {
    assert.equal((await fixture({ responses: [response] }).probe(url, 500, 1000)).ok, false);
  }
});

test('one deadline includes stalled DNS and input limits cannot disable bounds', async () => {
  const f = fixture({ dns: () => new Promise(resolve => setTimeout(() => resolve([address]), 50)) });
  assert.equal((await f.probe(url, 5, 1000)).ok, false);
  assert.equal(f.requests.length, 0);
  for (const [timeout, bytes] of [[0, 10], [10001, 10], [1.5, 10], [10, 0], [10, 256001]]) {
    assert.equal((await fixture().probe(url, timeout, bytes)).ok, false);
  }
});
