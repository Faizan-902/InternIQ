import nextEnv from '@next/env';
const { loadEnvConfig } = nextEnv;
import { neon } from '@neondatabase/serverless';
import { readFile } from 'node:fs/promises';
import { migrationStatements } from './migration-statements.mjs';
loadEnvConfig(process.cwd());
if (!process.env.DATABASE_URL) throw Error('DATABASE_URL is required');
const sql = neon(process.env.DATABASE_URL);
const migrations = await Promise.all(['001_workspace.sql', '002_authoritative_tracker.sql', '003_fixed_session_expiry.sql'].map(name => readFile(new URL('../migrations/' + name, import.meta.url), 'utf8')));
const statements = migrations.flatMap(migrationStatements);
// Versioned migration is intentionally repeatable; no application data is reset.
await sql.transaction(statements.map(statement => sql.query(statement)));
console.log('Neon workspace migration complete.');
