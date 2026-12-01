import { z } from 'zod';

const publicJob = z.object({
  title: z.string().optional(), text: z.string().optional(), description: z.string().optional(),
  descriptionPlain: z.string().optional(), content: z.string().optional(),
  location: z.object({ name: z.string().optional() }).optional(),
  categories: z.object({ location: z.string().optional() }).optional(),
});

function plainText(text: string) {
  return text
    .replace(/&(?:lt|gt|quot|amp|#39);/g, (entity) => ({ '&lt;': '<', '&gt;': '>', '&quot;': '"', '&amp;': '&', '&#39;': "'" }[entity] ?? entity))
    .replace(/<\/?[^>]{1,400}>/g, ' ')
    .replace(/\s+/g, ' ').trim();
}

export async function readKnownJob(url: URL) {
  const path = url.pathname.split('/').filter(Boolean);
  const [tenant, slug, id] = path;
  if (!tenant || !/^[a-zA-Z0-9_-]{1,80}$/.test(tenant)) return undefined;
  let api: URL;
  let provider: 'greenhouse' | 'lever';
  let recordId: string;
  if (['boards.greenhouse.io', 'job-boards.greenhouse.io'].includes(url.hostname)
    && slug === 'jobs' && id && /^\d{1,20}$/.test(id)) {
    api = new URL(`https://boards-api.greenhouse.io/v1/boards/${tenant}/jobs/${id}`);
    provider = 'greenhouse';
    recordId = id;
  } else if (['jobs.lever.co', 'jobs.eu.lever.co'].includes(url.hostname) && slug && /^[a-f\d-]{36}$/i.test(slug)) {
    const host = url.hostname === 'jobs.eu.lever.co' ? 'api.eu.lever.co' : 'api.lever.co';
    api = new URL(`https://${host}/v0/postings/${tenant}/${slug}`);
    api.searchParams.set('mode', 'json');
    provider = 'lever';
    recordId = slug;
  } else return undefined;

  try {
    const response = await fetch(api, {
      signal: AbortSignal.timeout(3500), redirect: 'error',
      headers: { Accept: 'application/json' }, cache: 'no-store',
    });
    if (!response.ok || !response.body) return undefined;
    const reader = response.body.getReader();
    let bytes = 0;
    try {
      const decoder = new TextDecoder();
      let json = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (bytes > 256_000) return undefined;
        json += decoder.decode(value, { stream: true });
      }
      const parsed = publicJob.safeParse(JSON.parse(json + decoder.decode()));
      if (!parsed.success) return undefined;
      const job = parsed.data;
      return {
        source: provider,
        sourceRecordId: recordId,
        canonicalUrl: url.href,
        retrievedAt: new Date().toISOString(),
        role: plainText(job.title ?? job.text ?? '').slice(0, 160),
        company: tenant,
        location: plainText(job.location?.name ?? job.categories?.location ?? '').slice(0, 160),
        description: plainText(job.descriptionPlain ?? job.content ?? job.description ?? '').slice(0, 4000),
      };
    } finally { await reader.cancel().catch(() => {}); }
  } catch {
    return undefined;
  }
}
