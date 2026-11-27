import nextEnv from '@next/env';
const { loadEnvConfig } = nextEnv;
import { neon } from '@neondatabase/serverless';
import { readFile } from 'node:fs/promises';
loadEnvConfig(process.cwd());
if (!process.env.DATABASE_URL) throw Error('DATABASE_URL is required');
const sql = neon(process.env.DATABASE_URL);
const migration = await readFile(new URL('../migrations/001_workspace.sql', import.meta.url), 'utf8');
// Versioned migration is intentionally repeatable; no application data is reset.
await sql.transaction(migration.split(';').map(statement => statement.trim()).filter(Boolean).map(statement => sql.query(statement)));
console.log('Neon workspace migration complete.');
