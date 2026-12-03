import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../../src/store/useAppStore.ts', import.meta.url), 'utf8');
const output = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const compiled = output.replace("from 'zustand'", `from '${import.meta.resolve('zustand')}'`);
const { useAppStore, workspaceSnapshot, restoreWorkspaceSnapshot, EMPTY_OPPORTUNITY } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`);

test('restoration keeps the searched role, run and retrieval timestamp instead of fetching a generic replacement', () => {
  const role = { ...EMPTY_OPPORTUNITY, id: 'query-specific-role', role: 'Python Intern', source: 'himalayas', retrievedAt: '2026-12-03T10:00:00Z' };
  const snapshot = { ...workspaceSnapshot(), opportunities: [role], selectedOpportunity: role, activeRunId: 'owned-query-run' };
  restoreWorkspaceSnapshot(snapshot);
  const restored = useAppStore.getState();
  assert.deepEqual(restored.opportunities, [role]);
  assert.equal(restored.selectedOpportunity.id, role.id);
  assert.equal(restored.activeRunId, 'owned-query-run');
  assert.equal(restored.opportunitiesRestored, true);
  assert.equal('opportunitiesRestored' in workspaceSnapshot(), false);
});

test('a live refresh clears the saved-results indicator and a profile correction invalidates previous results', () => {
  useAppStore.getState().setOpportunities([{ ...EMPTY_OPPORTUNITY, id: 'new-live-role' }]);
  assert.equal(useAppStore.getState().opportunitiesRestored, false);
  useAppStore.getState().updateProfile({ skills: ['Python'] });
  assert.deepEqual(useAppStore.getState().opportunities, []);
  assert.equal(useAppStore.getState().activeRunId, null);
  assert.equal(useAppStore.getState().profile.profileConfirmed, false);
});
