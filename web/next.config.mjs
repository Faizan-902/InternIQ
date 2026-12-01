import { fileURLToPath } from 'node:url';

/** @type {import('next').NextConfig} */
const config = {
  // Keep optional graph integration checks separate from the production build.
  distDir: process.env.INTERNIQ_WEB_TEST_BUILD === '1' ? '.next-test' : '.next',
  outputFileTracingRoot: fileURLToPath(new URL('.', import.meta.url)),
  serverExternalPackages: ['pdf-parse'],
  outputFileTracingIncludes: {
    '/api/*': [
      './node_modules/pdfjs-dist/legacy/build/pdf.worker.mjs',
      './node_modules/@napi-rs/canvas/**/*',
      './node_modules/@napi-rs/canvas-*/**/*',
    ],
  },
  reactStrictMode: true,
  async headers() {
    return [{ source: '/(.*)', headers: [
      { key: 'X-Content-Type-Options', value: 'nosniff' },
      { key: 'X-Frame-Options', value: 'DENY' },
      { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
      { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
    ] }];
  },
  ...(process.env.INTERNIQ_STANDALONE === '1' ? { output: 'standalone' } : {}),
};

export default config;
