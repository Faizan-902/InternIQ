import { fileURLToPath } from 'node:url';

/** @type {import('next').NextConfig} */
const config = {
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
  ...(process.env.INTERNIQ_STANDALONE === '1' ? { output: 'standalone' } : {}),
};

export default config;
