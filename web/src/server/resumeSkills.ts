import type { StudentProfile } from '../types';

const VOCABULARY = [
  'Python', 'JavaScript', 'TypeScript', 'Java', 'C++', 'C#', 'Go', 'Rust', 'Kotlin', 'Swift', 'SQL',
  'React', 'Next.js', 'Node.js', 'FastAPI', 'Django', 'Flask', 'HTML', 'CSS', 'Git', 'Linux', 'Docker',
  'Kubernetes', 'AWS', 'Azure', 'GCP', 'PyTorch', 'TensorFlow', 'Pandas', 'NumPy', 'Machine Learning',
  'Data Structures', 'Algorithms', 'PostgreSQL', 'MongoDB', 'Redis', 'REST API', 'LangGraph', 'FAISS',
];

const AMBIGUOUS_PROSE_SKILLS = new Set(['Go', 'Swift', 'Rust']);

const DEFAULT_PREFERENCES = {
  rolesPreference: ['SDE Intern', 'AI / ML Intern'],
  locationsPreference: ['Bengaluru', 'Remote'],
} as const;

function extractSkillsBlock(text: string): string {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const start = lines.findIndex((line) =>
    /^(?:technical\s+skills|core\s+skills|skills(?:\s*(?:&|and)\s*tools)?|technologies|tech\s+stack)\b\s*:?/i.test(line),
  );
  if (start < 0) return '';
  const collected: string[] = [];
  const firstAfterColon = lines[start].replace(
    /^(?:technical\s+skills|core\s+skills|skills(?:\s*(?:&|and)\s*tools)?|technologies|tech\s+stack)\b\s*:?\s*/i,
    '',
  );
  if (firstAfterColon) collected.push(firstAfterColon);
  for (const line of lines.slice(start + 1)) {
    if (
      /^(?:education|academic(?:\s+background)?|academics|projects?|experience|work\s+experience|internships?|certifications?|achievements?|awards?|publications?|languages?|references?|summary|objective|profile)\b\s*:?$/i.test(
        line,
      )
    ) {
      break;
    }
    collected.push(line);
    if (collected.length >= 16) break;
  }
  return collected.join('\n');
}

export function extractSkillsFromText(text: string): string[] {
  const sanitized = text.replace(/https?:\/\/\S+|www\.\S+|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi, ' ');
  const skillsBlock = extractSkillsBlock(sanitized);

  return VOCABULARY.filter((skill) => {
    const escaped = skill.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    if (AMBIGUOUS_PROSE_SKILLS.has(skill)) {
      if (skill === 'Go' && /(?<![\w+#])Golang(?![\w+#])/i.test(skillsBlock || sanitized)) {
        return true;
      }
      // Common English words (Go, Swift, Rust) must not match lowercase prose like "ready to go".
      const scope = skillsBlock || sanitized;
      const strictToken = skillsBlock
        ? new RegExp(`(?<![\\w+#])${escaped}(?![\\w+#])`)
        : new RegExp(`(?:^|[,|/•·]\\s*)${escaped}(?=\\s*(?:[,|/•·\\n]|$))`, 'm');
      if (!strictToken.test(scope)) return false;
      if (skill === 'Go' && /\bGo\s+(?:to|for|live|through|into|ahead|back)\b/.test(scope)) {
        return new RegExp(`(?:^|[,|/•·]\\s*)Go(?=\\s*(?:[,|/•·\\n]|$))`, 'm').test(scope);
      }
      return true;
    }
    return new RegExp(`(?<![\\w+#])${escaped}(?![\\w+#])`, 'i').test(sanitized);
  });
}

function extractEducationBlock(text: string): string {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const start = lines.findIndex((line) => /^(?:education|academic(?:\s+background)?|academics)\b\s*:?/i.test(line));
  if (start < 0) return '';
  const collected: string[] = [];
  const afterColon = lines[start].replace(/^(?:education|academic(?:\s+background)?|academics)\b\s*:?\s*/i, '');
  if (afterColon) collected.push(afterColon);
  for (const line of lines.slice(start + 1)) {
    if (/^(?:skills|technical skills|projects?|experience|work\s+experience|internships?|certifications?|achievements?|languages?|references)\b\s*:?$/i.test(line)) {
      break;
    }
    collected.push(line);
    if (collected.length >= 12) break;
  }
  return collected.join('\n');
}

function extractInstitution(scope: string): string | undefined {
  const segments = scope
    .split(/[\n|•]+/)
    .map((s) => s.trim())
    .filter(Boolean);

  for (const seg of segments) {
    if (
      /\b(?:matriculation|intermediate|class\s+x\b|class\s+xii\b|sr\s+sec|high\s+school)\b/i.test(seg) ||
      /\b(?:exam|degree|qualification|course)\b.*\b(?:institute|university|college|board)\b/i.test(seg) ||
      /^(?:year|tenure|duration)\b.*\b(?:institute|cgpa|marks|percentage)\b/i.test(seg)
    ) {
      continue;
    }
    const cleaned = seg.replace(/^(?:university|institution|college)\s*[:\-–]\s*/i, '');
    const withCampus = cleaned.match(
      /\b([A-Z][A-Za-z0-9&.'’\s-]{2,80}?(?:University|Institute(?:\s+of\s+[A-Za-z\s]+)?|College(?:\s+of\s+[A-Za-z\s]+)?|School\s+of\s+[A-Za-z\s]+|Academy)(?:\s*,\s*[A-Z][A-Za-z0-9-]{2,30})?)/,
    );
    if (withCampus) {
      const value = withCampus[1].replace(/\s{2,}/g, ' ').replace(/^[\s,:-]+|[\s,:-]+$/g, '');
      if (!/^(?:university|institute|college|school|academy|(?:exam|degree|qualification|board|school)\s+(?:institute|university|college))$/i.test(value)) {
        return value.slice(0, 160);
      }
    }
    const abbr = cleaned.match(/\b((?:IIT|NIT|IIIT|BITS|VIT|SRM|NSUT|DTU|IIEST)\s+[A-Za-z0-9][A-Za-z0-9\s-]{1,40}?)(?=\s*(?:[,|–-]|\d{4}|CGPA|GPA|$))/i);
    if (abbr) {
      return abbr[1].trim().slice(0, 160);
    }
  }
  return undefined;
}

function extractGpa(text: string, eduScope = ''): { gpa?: number; gpaScale?: number } {
  const withScale = text.match(
    /\b(?:CGPA|GPA)\s*[:\-–]?\s*(\d+(?:\.\d{1,2})?)\s*(?:\/|out\s+of)\s*(4(?:\.0)?|10(?:\.0)?)\b/i,
  );
  if (withScale) {
    const val = Number(withScale[1]);
    const scale = Number(withScale[2]);
    if (Number.isFinite(val) && Number.isFinite(scale) && val >= 0 && val <= scale) {
      return { gpa: val, gpaScale: scale };
    }
  }

  // Table-style education rows (e.g. "CGPA/Marks" header on previous line, "8.56/10.0" on row)
  if (eduScope) {
    const tableScale = eduScope.match(/\b(\d+\.\d{1,2})\s*\/\s*(4(?:\.0)?|10(?:\.0)?)\b/);
    if (tableScale) {
      const val = Number(tableScale[1]);
      const scale = Number(tableScale[2]);
      if (Number.isFinite(val) && Number.isFinite(scale) && val >= 0 && val <= scale) {
        return { gpa: val, gpaScale: scale };
      }
    }
  }

  const labelFirst = text.match(/\b(CGPA|GPA)\s*[:\-–]?\s*(\d+(?:\.\d{1,2})?)\b/i);
  const valueFirst = text.match(/\b(\d+(?:\.\d{1,2})?)\s*(CGPA|GPA)\b/i);
  const match = labelFirst ? { label: labelFirst[1].toUpperCase(), raw: labelFirst[2] }
    : valueFirst ? { label: valueFirst[2].toUpperCase(), raw: valueFirst[1] }
      : null;

  if (match) {
    const val = Number(match.raw);
    if (Number.isFinite(val) && val >= 0 && val <= 10) {
      // Only infer scale when > 4.0 (cannot be 4-point scale); never guess when <= 4.0 without explicit denominator.
      return val > 4 ? { gpa: val, gpaScale: 10 } : { gpa: val };
    }
  }
  return {};
}

export function extractProfileFromText(text: string, filename: string): StudentProfile {
  const lines = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => !!line && !/^-+\s*\d+\s+of\s+\d+\s*-+$/i.test(line));

  const fullName =
    lines
      .slice(0, 5)
      .find(
        (line) =>
          /^[\p{L}][\p{L} .'-]{2,58}$/u.test(line) &&
          !/resume|profile|education|portfolio|curriculum/i.test(line),
      ) || '';

  const degree =
    text.match(
      /\b(?:B\.?\s*Tech|B\.?\s*Sc|B\.?\s*E\.?|BCA|M\.?\s*Tech|MCA|Bachelor of (?:Science|Technology|Engineering)|Master of (?:Science|Technology))\b/i,
    )?.[0] || '';

  const eduText = extractEducationBlock(text);
  const eduScope = eduText || text;
  const institution = extractInstitution(eduScope);

  const branchMatch =
    eduScope.match(
      /\b(?:Computer Science(?:\s*(?:&|and)\s*Engineering)?|Information Technology|Artificial Intelligence(?:\s*(?:&|and)\s*Machine Learning)?|Machine Learning|Data Science|Electronics(?:\s*(?:&|and)\s*Communication)?(?:\s*Engineering)?|Mechanical Engineering|Civil Engineering)\b/i,
    )?.[0] || (degree ? eduScope.match(/\b(?:CSE|AI\s*(?:&|\/)\s*ML|AIML|ECE)\b/i)?.[0] : undefined);

  const branch = branchMatch
    ? /^cse$/i.test(branchMatch)
      ? 'Computer Science'
      : /^(?:ai\s*(?:&|\/)\s*ml|aiml)$/i.test(branchMatch)
        ? 'Artificial Intelligence'
        : /^ece$/i.test(branchMatch)
          ? 'Electronics and Communication'
          : branchMatch
    : undefined;

  const explicitYear = text.match(
    /\b(?:expected(?:\s+graduation)?|graduat(?:e|ion|ing)|class\s+of|batch\s+of)\s*:?\s*(?:[A-Za-z]+\s+)?(20\d{2})\b/i,
  )?.[1];
  const eduRangeYear = (
    eduText ||
    text.match(/[^\n]*(?:B\.?\s*Tech|B\.?\s*Sc|B\.?\s*E\.?|BCA|M\.?\s*Tech|MCA|Bachelor|Master)[^\n]*/i)?.[0] ||
    ''
  ).match(/\b20\d{2}\s*[-–—to]+\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+)?(20\d{2})\b/i)?.[1];
  const year = explicitYear || eduRangeYear;

  const gpaInfo = extractGpa(eduText || text, eduScope);
  const skills = extractSkillsFromText(text);

  const projStart = lines.findIndex((line) => /^(?:academic\s+|key\s+)?projects?\s*:?$/i.test(line));
  const projects: string[] = [];
  if (projStart >= 0) {
    for (const line of lines.slice(projStart + 1)) {
      if (/^(?:education|skills|technical skills|experience|certifications|achievements|relevant coursework|languages|references)\s*:?$/i.test(line)) {
        break;
      }
      const cleanLine = line.replace(/^[\u0080-\u009f•–\-ˆ\u2022❖▪▸►◦]+\s*/, '').trim();
      if (!cleanLine) continue;
      const bullet = /^[\u0080-\u009f•–\-ˆ\u2022❖▪▸►◦]/.test(line.trim());
      const action = /^(?:built|developed|engineered|secured|designed|planned|collaborated|co-led|implemented|created)\b/i.test(cleanLine);
      if ((!bullet && !action && projects.length < 8) || !projects.length) {
        projects.push(cleanLine);
      } else if (projects.length) {
        const index = projects.length - 1;
        projects[index] = (projects[index] + ' ' + cleanLine).slice(0, 3500);
      }
    }
  }

  return {
    name: fullName,
    email: text.match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i)?.[0] || '',
    degree,
    ...(institution ? { institution } : {}),
    branch,
    graduationYear: year ? Number(year) : null,
    skills,
    projects,
    ...gpaInfo,
    rolesPreference: [...DEFAULT_PREFERENCES.rolesPreference],
    locationsPreference: [...DEFAULT_PREFERENCES.locationsPreference],
    rawFilename: filename.slice(0, 160),
    resumeParsed: true,
    profileConfirmed: false,
  };
}
