import { PDFParse } from 'pdf-parse';
import mammoth from 'mammoth';
import { PDFDocument, StandardFonts } from 'pdf-lib';
import type { StudentProfile } from '../types';

const MAX_BYTES = 5 * 1024 * 1024;
const vocabulary = [
  'Python', 'JavaScript', 'TypeScript', 'Java', 'C++', 'C#', 'Go', 'Rust', 'Kotlin', 'Swift', 'SQL',
  'React', 'Next.js', 'Node.js', 'FastAPI', 'Django', 'Flask', 'HTML', 'CSS', 'Git', 'Linux', 'Docker',
  'Kubernetes', 'AWS', 'Azure', 'GCP', 'PyTorch', 'TensorFlow', 'Pandas', 'NumPy', 'Machine Learning',
  'Data Structures', 'Algorithms', 'PostgreSQL', 'MongoDB', 'Redis', 'REST API', 'LangGraph', 'FAISS',
];

const defaults = {
  rolesPreference: ['SDE Intern', 'AI / ML Intern'],
  locationsPreference: ['Bengaluru', 'Remote'],
} as const;

export async function extractResume(file: File): Promise<StudentProfile> {
  if (!/\.(pdf|docx)$/i.test(file.name) || !file.size || file.size > MAX_BYTES) {
    throw new Error('Choose a PDF or DOCX résumé up to 5 MB.');
  }
  const buffer = Buffer.from(await file.arrayBuffer());
  let text: string;
  try {
    if (/\.pdf$/i.test(file.name)) {
      const parser = new PDFParse({ data: buffer, isEvalSupported: false });
      try { text = (await parser.getText({ first: 25 })).text; }
      finally { await parser.destroy(); }
    } else {
      text = (await mammoth.extractRawText({ buffer })).value;
    }
  } catch {
    throw new Error('The document could not be parsed. Upload a readable PDF or DOCX.');
  }
  if (!text.trim()) throw new Error('This résumé has no readable text. Upload a text-based PDF or DOCX.');
  return profileFromText(text.slice(0, 50_000), file.name);
}

function extractEducationBlock(text: string): string {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const start = lines.findIndex((line) => /^(?:education|academic background|academics)\b/i.test(line));
  if (start < 0) return '';
  const collected: string[] = [];
  for (const line of lines.slice(start + 1)) {
    if (/^(?:skills|technical skills|projects?|experience|internships?|certifications?|achievements?|languages?|references)\b\s*:?$/i.test(line)) break;
    collected.push(line);
    if (collected.length >= 12) break;
  }
  return collected.join('\n');
}

function profileFromText(text: string, name: string): StudentProfile {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(line => !!line && !/^-+\s*\d+\s+of\s+\d+\s*-+$/i.test(line));
  const fullName = lines.slice(0, 5).find((line) => /^[\p{L}][\p{L} .'-]{2,58}$/u.test(line) && !/resume|profile|education|portfolio|curriculum/i.test(line)) || '';
  const degree = text.match(/\b(?:B\.?\s*Tech|B\.?\s*Sc|B\.?\s*E\.?|BCA|M\.?\s*Tech|MCA|Bachelor of (?:Science|Technology|Engineering)|Master of (?:Science|Technology))\b/i)?.[0] || '';
  const eduText = extractEducationBlock(text);
  const branchScope = eduText || text;
  const branchMatch =
    branchScope.match(/\b(?:Computer Science(?:\s*(?:&|and)\s*Engineering)?|Information Technology|Artificial Intelligence(?:\s*(?:&|and)\s*Machine Learning)?|Machine Learning|Data Science|Electronics(?:\s*(?:&|and)\s*Communication)?(?:\s*Engineering)?|Mechanical Engineering|Civil Engineering)\b/i)?.[0]
    || (degree ? branchScope.match(/\b(?:CSE|AI\s*(?:&|\/)\s*ML|AIML|ECE)\b/i)?.[0] : undefined);
  const branch = branchMatch
    ? (/^cse$/i.test(branchMatch) ? 'Computer Science'
      : /^(?:ai\s*(?:&|\/)\s*ml|aiml)$/i.test(branchMatch) ? 'Artificial Intelligence'
      : /^ece$/i.test(branchMatch) ? 'Electronics and Communication'
      : branchMatch)
    : undefined;
  const explicitYear = text.match(/\b(?:expected(?:\s+graduation)?|graduat(?:e|ion|ing)|class\s+of)\s*:?\s*(?:[A-Za-z]+\s+)?(20\d{2})\b/i)?.[1];
  const eduRangeYear = (eduText || text.match(/[^\n]*(?:B\.?\s*Tech|B\.?\s*Sc|B\.?\s*E\.?|BCA|M\.?\s*Tech|MCA|Bachelor|Master)[^\n]*/i)?.[0] || '')
    .match(/\b20\d{2}\s*[-–—to]+\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+)?(20\d{2})\b/i)?.[1];
  const year = explicitYear || eduRangeYear;
  const gpa = text.match(/\b(?:CGPA|GPA)\s*:?\s*(\d+(?:\.\d+)?)\s*\/\s*(4(?:\.0)?|10(?:\.0)?)\b/i);
  const skills = vocabulary.filter((skill) => {
    const escaped = skill.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return new RegExp(`(?<![\\w+#])${escaped}(?![\\w+#])`, 'i').test(text);
  });
  const start = lines.findIndex((line) => /^projects?\s*:?$/i.test(line));
  const projects: string[] = [];
  if (start >= 0) {
    for (const line of lines.slice(start + 1)) {
      if (/^(?:education|skills|experience|certifications|achievements|languages|references)\s*:?$/i.test(line)) break;
      projects.push(line.replace(/^[•–-]\s*/, '').slice(0, 500));
      if (projects.length === 8) break;
    }
  }
  return {
    name: fullName, email: text.match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i)?.[0] || '',
    degree, branch, graduationYear: year ? Number(year) : null, skills, projects,
    ...(gpa && Number(gpa[1]) <= Number(gpa[2]) ? { gpa: Number(gpa[1]), gpaScale: Number(gpa[2]) } : {}),
    rolesPreference: [...defaults.rolesPreference], locationsPreference: [...defaults.locationsPreference],
    rawFilename: name.slice(0, 160), resumeParsed: true, profileConfirmed: false,
  };
}

export async function sampleResume() {
  const doc = await PDFDocument.create();
  const page = doc.addPage();
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const lines = [
    'Asha Sample', 'asha@example.test', 'Education', 'B.Tech Computer Science', 'Expected graduation 2027',
    'Skills', 'Python, Git, React, JavaScript, SQL, Linux, Docker, PostgreSQL, REST API,',
    'Data Structures, Algorithms, Pandas, Machine Learning, TypeScript',
    'Projects', 'Built a Python and SQL course planner that helps students compare prerequisites.',
    'Developed a React and TypeScript interface for a campus events catalogue.',
  ];
  lines.forEach((line, index) => page.drawText(line, { x: 54, y: 760 - index * 24, font, size: 12 }));
  const bytes = await doc.save();
  return new File([Buffer.from(bytes)], 'Sample-CS-student-resume.pdf', { type: 'application/pdf' });
}
