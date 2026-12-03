"""Conservative storage configuration classification, independent of tracker type."""


def checkpoint_storage_kind(checkpointer):
    backend = getattr(checkpointer, "backend", None)
    if getattr(backend, "dialect", None) == "postgres":
        return "postgres_durable"
    path = getattr(checkpointer, "db_path", None) or getattr(backend, "db_path", None)
    if path and str(path) != ":memory:":
        return "sqlite_durable"
    return "in_memory"
