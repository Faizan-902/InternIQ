import type { ListingSource } from '../types';

const MONTHS: Record<string, string> = {
  jan: '01', january: '01', feb: '02', february: '02', mar: '03', march: '03',
  apr: '04', april: '04', may: '05', jun: '06', june: '06', jul: '07', july: '07',
  aug: '08', august: '08', sep: '09', sept: '09', september: '09', oct: '10', october: '10',
  nov: '11', november: '11', dec: '12', december: '12',
};

export function extractExplicitDeadline(text: string): string | null {
  const iso = text.match(/\b(?:deadline|apply\s+by|closes?\s+on|closing\s+date|due\s+date)\s*:?\s*(20\d{2}-\d{2}-\d{2})\b/i);
  if (iso) return iso[1];
  const named = text.match(
    /\b(?:deadline|apply\s+by|closes?\s+on|closing\s+date|due\s+date)\s*:?\s*([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b/i,
  );
  if (named) {
    const month = MONTHS[named[1].toLowerCase()];
    if (month) return `${named[3]}-${month}-${named[2].padStart(2, '0')}`;
  }
  return null;
}

export function detectWorkMode(location: string, description: string): ListingSource['workMode'] {
  const loc = location.toLowerCase();
  const desc = description.slice(0, 1500).toLowerCase();
  if (/\bremote\b/.test(loc)) return 'remote';
  if (/\bhybrid\b/.test(loc)) return 'hybrid';
  if (/\b(?:on[- ]?site|in[- ]?office|in[- ]?person)\b/.test(loc)) return 'on_site';
  if (/\bremote[- ]first\b|\b100%\s*remote\b|\bfully\s*remote\b/.test(desc)) return 'remote';
  if (/\bhybrid\b/.test(desc)) return 'hybrid';
  return 'unknown';
}

export function extractEligibleYears(text: string): number[] {
  const years = new Set<number>();
  const contextMatches = text.matchAll(
    /(?:graduat(?:e|es|ing|ion)|class\s+of|batch\s+of|returning\s+to\s+school\s+in|expected\s+graduation)[^.\n]{0,80}/gi,
  );
  for (const match of contextMatches) {
    const found = match[0].match(/\b(202[5-9]|203[0-5])\b/g);
    if (found) {
      for (const y of found) years.add(Number(y));
    }
  }
  return Array.from(years).sort();
}

export function extractEligibleBranches(text: string): string[] {
  const branches = new Set<string>();
  const reqScope = text.match(/(?:pursuing|enrolled\s+in|degree\s+in|majoring\s+in|studying)[^.\n]{0,160}/gi) ?? [];
  const joined = reqScope.join(' ');
  if (/\bcomputer science\b|\bcs\b/i.test(joined)) branches.add('Computer Science');
  if (/\binformation technology\b/i.test(joined)) branches.add('Information Technology');
  if (/\bdata science\b/i.test(joined)) branches.add('Data Science');
  if (/\bartificial intelligence\b|\bmachine learning\b/i.test(joined)) branches.add('Artificial Intelligence');
  if (/\belectrical\b|\belectronics\b/i.test(joined)) branches.add('Electronics');
  if (/\bsoftware engineering\b/i.test(joined)) branches.add('Software Engineering');
  return Array.from(branches);
}

export function extractMinGpa(text: string): { minGpa?: number; gpaScale?: number } {
  const m = text.match(
    /\b(?:minimum|min\.?|at\s+least)\s+(?:CGPA|GPA)\s*(?:of|:|>=)?\s*(\d+(?:\.\d{1,2})?)\s*(?:\/\s*(4(?:\.0)?|10(?:\.0)?))?/i,
  );
  if (!m) return {};
  const val = Number(m[1]);
  const scale = m[2] ? Number(m[2]) : val > 4 && val <= 10 ? 10 : undefined;
  if (!Number.isFinite(val) || val <= 0 || val > 10) return {};
  return scale ? { minGpa: val, gpaScale: scale } : {};
}
