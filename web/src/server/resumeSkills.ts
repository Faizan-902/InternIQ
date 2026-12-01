const VOCABULARY = [
  'Python', 'JavaScript', 'TypeScript', 'Java', 'C++', 'C#', 'Go', 'Rust', 'Kotlin', 'Swift', 'SQL',
  'React', 'Next.js', 'Node.js', 'FastAPI', 'Django', 'Flask', 'HTML', 'CSS', 'Git', 'Linux', 'Docker',
  'Kubernetes', 'AWS', 'Azure', 'GCP', 'PyTorch', 'TensorFlow', 'Pandas', 'NumPy', 'Machine Learning',
  'Data Structures', 'Algorithms', 'PostgreSQL', 'MongoDB', 'Redis', 'REST API', 'LangGraph', 'FAISS',
];

const AMBIGUOUS_PROSE_SKILLS = new Set(['Go', 'Swift', 'Rust']);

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
