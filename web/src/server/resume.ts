import { PDFParse } from 'pdf-parse';
import mammoth from 'mammoth';
import { PDFDocument, StandardFonts } from 'pdf-lib';
import type { StudentProfile } from '../types';
import { extractProfileFromText } from './resumeSkills';

const MAX_BYTES = 5 * 1024 * 1024;

export async function extractResume(file: File): Promise<StudentProfile> {
  if (!/\.(pdf|docx)$/i.test(file.name) || !file.size || file.size > MAX_BYTES) {
    throw new Error('Choose a PDF or DOCX résumé up to 5 MB.');
  }
  const buffer = Buffer.from(await file.arrayBuffer());
  let text: string;
  try {
    if (/\.pdf$/i.test(file.name)) {
      const parser = new PDFParse({ data: buffer, isEvalSupported: false });
      try {
        text = (await parser.getText({ first: 25 })).text;
      } finally {
        await parser.destroy();
      }
    } else {
      text = (await mammoth.extractRawText({ buffer })).value;
    }
  } catch {
    throw new Error('The document could not be parsed. Upload a readable PDF or DOCX.');
  }
  if (!text.trim()) throw new Error('This résumé has no readable text. Upload a text-based PDF or DOCX.');
  return extractProfileFromText(text.slice(0, 50_000), file.name);
}

export async function sampleResume() {
  const doc = await PDFDocument.create();
  const page = doc.addPage();
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const lines = [
    'Asha Sample',
    'asha@example.test',
    'Education',
    'S-VYASA University',
    'B.Tech Computer Science, CGPA: 8.6/10',
    'Expected graduation 2027',
    'Skills',
    'Python, Git, React, JavaScript, SQL, Linux, Docker, PostgreSQL, REST API,',
    'Data Structures, Algorithms, Pandas, Machine Learning, TypeScript',
    'Projects',
    'Built a Python and SQL course planner that helps students compare prerequisites.',
    'Developed a React and TypeScript interface for a campus events catalogue.',
  ];
  lines.forEach((line, index) => page.drawText(line, { x: 54, y: 760 - index * 24, font, size: 12 }));
  const bytes = await doc.save();
  return new File([Buffer.from(bytes)], 'Sample-CS-student-resume.pdf', { type: 'application/pdf' });
}
