"""Erasure preserves cross-workspace isolation while bounding Neon round trips."""
import json

import httpx

from tools.persistence import NeonPostgresBackend
from tools.tracker import ApplicationTracker


def test_neon_erasure_uses_one_atomic_delete_batch_and_six_http_calls():
    requests = []

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        query = payload.get('query', '')
        if 'information_schema.columns' in query:
            rows = [{'column_name': 'thread_id'}]
        elif 'COUNT(*) AS total' in query:
            rows = [{'table_name': 'profiles', 'total': '2'},
                    {'table_name': 'langgraph_checkpoints', 'total': '3'}]
        else:
            rows = []
        return httpx.Response(200, json={'rows': rows, 'rowCount': len(rows)})

    client = httpx.Client(transport=httpx.MockTransport(respond))
    backend = NeonPostgresBackend('postgresql://test:test@example.invalid/test', client=client)
    tracker = ApplicationTracker.__new__(ApplicationTracker)
    tracker.backend, tracker.workspace_id = backend, 'owner'
    try:
        receipt = tracker.delete_workspace_with_receipt()
    finally:
        client.close()
    assert len(requests) == 6
    assert receipt['deleted_counts']['profiles'] == 2
    assert receipt['deleted_counts']['langgraph_checkpoints'] == 3
    batches = [payload['queries'] for payload in requests if 'queries' in payload]
    assert len(batches) == 1
    writes = batches[0]
    revoke_position = next(i for i, item in enumerate(requests) if item.get('query', '').startswith('INSERT INTO revoked_checkpoint_threads'))
    count_position = next(i for i, item in enumerate(requests) if 'COUNT(*) AS total' in item.get('query', ''))
    assert revoke_position < count_position
    assert all(not item['query'].lstrip().startswith('SELECT') for item in writes)
    assert all('owner' not in item['query'] for item in writes)
    checkpoint_delete = next(i for i, item in enumerate(writes) if item['query'].startswith('DELETE FROM lg_checkpoints'))
    run_delete = next(i for i, item in enumerate(writes) if item['query'].startswith('DELETE FROM runs '))
    assert checkpoint_delete < run_delete


def test_erasure_removes_bare_and_namespaced_checkpoints_only_for_owner(tmp_path):
    tracker = ApplicationTracker(str(tmp_path / 'erasure.db'))
    tracker.create_checkpointer()
    for owner, run in [('owner', 'run-a'), ('other', 'run-b')]:
        tracker.save_run(run, 'synthetic', 'running', workspace_id=owner)
        for thread in (run, f'{owner}:{run}'):
            tracker.backend.execute(
                'INSERT INTO lg_checkpoints (thread_id,checkpoint_ns,checkpoint_id,checkpoint_type,checkpoint_b64,metadata_type,metadata_b64) VALUES (?,?,?,?,?,?,?)',
                (thread, '', '1', 'json', 'e30=', 'json', 'e30='),
            )
    receipt = tracker.delete_workspace_with_receipt(workspace_id='owner')
    assert receipt['deleted_counts']['runs'] == 1
    assert receipt['deleted_counts']['langgraph_checkpoints'] == 2
    assert {r['thread_id'] for r in tracker.backend.fetchall('SELECT thread_id FROM lg_checkpoints')} == {'run-b', 'other:run-b'}
    assert {r['thread_id'] for r in tracker.backend.fetchall('SELECT thread_id FROM revoked_checkpoint_threads')} == {'run-a', 'owner:run-a'}
    repeated = tracker.delete_workspace_with_receipt(workspace_id='owner')
    assert not any(repeated['deleted_counts'].values())
    assert len(tracker.list_runs(workspace_id='other')) == 1
