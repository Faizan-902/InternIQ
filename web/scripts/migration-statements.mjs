/** Explicit boundaries support PostgreSQL function bodies containing semicolons. */
export function migrationStatements(source) {
  return (source.includes('-- interniq:statement')
    ? source.split(/^-- interniq:statement\s*$/m) : source.split(';'))
    .map(statement => statement.trim())
    .filter(statement => statement && !statement.split('\n').every(line => !line.trim() || line.trim().startsWith('--')));
}
