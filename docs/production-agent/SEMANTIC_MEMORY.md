# Semantic listing memory

Local implementation, not a production-readiness declaration. The authoritative composite ranker and eligibility rules remain separate from memory retrieval.

## Model and query behavior

Listing memory now uses the installed `sentence-transformers/all-MiniLM-L6-v2` at immutable revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. It shares the ranker's offline-only model loader, CPU execution and `trust_remote_code=False`. Native Torch is warmed on the constructing thread before graph workers start.

Whitespace is collapsed, input is capped at 12,000 characters, and the pinned model applies its own token limit. Output is finite, normalized, float32 and 384-dimensional. The exact model/revision/preprocessing/normalization identity is stored at the index and document levels. Query strings and query vectors are not persisted. Profile skills/project titles and preference roles/domains/locations form the query. This retrieval helper does not independently establish eligibility, freshness or student competency.

FAISS `IndexFlatIP` operates over normalized vectors, so its raw score is cosine similarity. It can be negative; it is not an eligibility probability or the application's composite ranking score. Distinct software and design queries changed the retrieval order in actual pinned-model tests. This does not demonstrate live search/provider behavior.

Official interfaces checked:

- [SentenceTransformer constructor and encode API](https://www.sbert.net/docs/package_reference/sentence_transformer/model.html): revision, local-only loading, normalized NumPy output.
- [FAISS metric guidance](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances): normalized database/query vectors and inner product for cosine similarity.

## Ownership and lifecycle

The existing generic/legacy vector store is preserved. The new listing store uses `<configured FAISS path>.semantic.bin` and its `.meta.json` companion. Old hashed vectors are never reinterpreted as semantic embeddings. A model/preprocessing identity mismatch fails closed and requests an explicit rebuild.

Internal document keys hash the JSON pair `(workspace ID, listing ID)`. Public results retain the original listing ID and expose the internal key separately. Scope is mandatory for listing insert/query operations; the graph supplies the workspace ID rather than a potentially shared profile ID. Metadata includes source-returned URL, source ID/record ID, retrieval timestamp, title, organization, text hash and embedding identity. These fields preserve provenance; their presence is not employer/link verification.

The atomically replaced JSON snapshot is authoritative for semantic vectors and identifier mapping. Semantic reload rebuilds FAISS from those validated vectors rather than trusting a potentially interrupted binary write. API/worker instances refresh the snapshot when its inode/mtime/size changes. This prevents stale reads and stale deletion in the tested shared-disk process layout; it does not provide a transaction across concurrent workspace deletion and new run creation.

Repeated identical content reuses its vector and refreshes provenance. Changed content replaces its scoped entry and compacts stale flat-index slots. Scoped deletion physically compacts that workspace out of both the semantic and legacy/generic stores. File deletion failures propagate rather than producing a successful erasure claim. External copies, separately managed backups, filesystem snapshots and platform logs remain outside this module's deletion receipt.

## Explicit rebuild

Stop the API and worker for maintenance, preserve the configured database, and use the same environment/storage path:

```sh
.venv/bin/python -m backend.rebuild_memory
```

The command requires the pinned local model, acquires the database graph-writer lease and rebuilds only the derived semantic cache from stored opportunity snapshots grouped by workspace. It refuses a busy worker. The canonical snapshot is published after encoding succeeds; source rows and the legacy/generic index remain intact. Old unrecorded discovery cache entries are omitted and can be rediscovered. A model revision change must update the identity and pass this rebuild/acceptance process; deleting or replacing source records is unnecessary.

## Verification and limits

The latest Python suite passed **412 tests** in 16.51 seconds. See [workspace lifecycle verification](evidence/WORKSPACE_LIFECYCLE_VERIFICATION.md) for newer closure, file-lock and retention evidence. Twelve dedicated semantic-memory tests executed the actual installed model and checked normalized vectors, distinct-query order, duplicate IDs across workspaces, reload/deletion, identity mismatch, damaged binary recovery, upsert compaction, missing-model failure, invalid vectors, explicit rebuild, worker exclusion and stale API/worker refresh.

`evidence/semantic-memory-local-http.json` records **six passed checks** through actual local API and separate worker processes. Its additional check deleted worker-written semantic vectors, checkpoints and tracker data through the API. Generation remained explicitly offline/deterministic and the listings were synthetic fixtures; no real application was submitted.

`evidence/semantic-model-runtime.json` records actual model dimensions, token limit, vector norms and example cosine. Full hosted AI/live-source acceptance, automatic retention across all stores, concurrent deletion/run tombstones, multi-host vector storage and production container execution remain pending. Deterministic/hash fallback is never presented as semantic memory; development may omit unavailable semantic retrieval, while production raises an explicit error.
