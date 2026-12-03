const genericWords = new Set(['intern', 'internship', 'internships', 'interns', 'and', 'or']);

function roleWords(value: string): string[] {
  return value.toLowerCase()
    .replace(/\b(?:sde|swe|software (?:developer|development|engineering|engineers?))\b/g, 'software engineer')
    .replace(/\b(?:front[\s-]?end)\b/g, 'frontend')
    .replace(/\b(?:back[\s-]?end)\b/g, 'backend')
    .replace(/\bfull[\s-]?stack\b/g, 'fullstack')
    .replace(/\bartificial intelligence\b/g, 'ai')
    .replace(/\bmachine learning\b/g, 'ml')
    .replace(/\bdata (?:engineer|engineering)\b/g, 'data engineer')
    .split(/[^a-z0-9+#]+/)
    .filter(word => word && !genericWords.has(word));
}

export function matchesTargetRole(title: string, preferences: readonly string[]): boolean {
  const titleWords = new Set(roleWords(title));
  return preferences.some(preference =>
    preference.split(/\s*\/\s*|\s+or\s+/i).some(alternative => {
      const terms = roleWords(alternative);
      return terms.length > 0 && terms.every(word => titleWords.has(word));
    }),
  );
}
