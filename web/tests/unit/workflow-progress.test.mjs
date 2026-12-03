import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/server/workflow/progress.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const { createPortalProgressEvent, formatNodeMessage } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('actual planner queries and tool outcomes reach the execution trace', () => {
  const plan = createPortalProgressEvent('plan', { current_plan: { planner_type: 'llm', search_queries: ['React internship India'], target_sources: ['job_search'] }, iteration: 2 });
  assert.deepEqual(plan.queries, ['React internship India']);
  assert.match(plan.message, /React internship India/);
  assert.doesNotMatch(plan.message, /broadened/);
  const tools = [{ tool: 'search_opportunities', provider: 'adzuna', query: 'React internship India', status: 'empty', count: 0, duration_ms: 20, cached: false }];
  const act = createPortalProgressEvent('act', { listings: [], tool_events: tools, source_status: { job_search: 'empty' } });
  assert.deepEqual(act.toolEvents, tools);
  assert.deepEqual(act.sourceStatus, { job_search: 'empty' });
  assert.match(act.message, /empty \(0 results\)/);
});

test('ordinary end of discovery does not claim a student decision was recorded', () => {
  assert.doesNotMatch(formatNodeMessage('complete', {}), /decision recorded/);
  assert.match(formatNodeMessage('record', {}), /decision recorded/);
});

test('ranking trace distinguishes review scores from eligible application candidates', () => {
  const message = formatNodeMessage('rank', { ranked_listing_ids: ['eligible'], review_ranked_listing_ids: ['unknown-a', 'unknown-b'], ranking_weights_version: 'ranker_v2' });
  assert.match(message, /1 eligible safe listings and scored 2 review-needed roles/);
  assert.match(message, /do not authorize application preparation/);
});

test('employer-feed traces identify the board without inventing a search query', () => {
  const message = formatNodeMessage('act', { listings: [], tool_events: [{ provider: 'greenhouse', target_identifier: 'fixture', status: 'ok', count: 20, internship_count: 3 }] });
  assert.match(message, /greenhouse: fixture/);
  assert.match(message, /3 internship candidates/);
  assert.doesNotMatch(message, /undefined/);
});
