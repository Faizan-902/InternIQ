"""The convenience launcher must not inherit hosted engine storage or stale URLs."""

from scripts.run_local import configuration


def test_local_launcher_isolates_model_secret_and_engine_storage(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / ".env").write_text("LLM_PROVIDER=gemini\nGEMINI_API_KEY=synthetic-key\nDATABASE_URL=postgres://synthetic-root\nINTERNIQ_INLINE_WORKER=1\n")
    (tmp_path / "web/.env.local").write_text("DATABASE_URL=postgres://synthetic-frontend\nINTERNIQ_BACKEND_URL=https://old.example.com\nINTERNIQ_ENGINE_URL=https://old.example.com/verification\nGEMINI_API_KEY=synthetic-old-key\n")
    engine, web = configuration(tmp_path, {"GEMINI_API_KEY": "synthetic-inherited"},
                                api_port=8765, web_port=5678, service_key="synthetic-service-key")
    assert engine["GEMINI_API_KEY"] == "synthetic-key"
    assert not any(key.startswith(("LLM_", "GEMINI_")) for key in web)
    assert engine["DATABASE_URL"] == engine["INTERNIQ_DATABASE_URL"] == ""
    assert web["DATABASE_URL"] == "postgres://synthetic-root"
    assert web["INTERNIQ_ENGINE_URL"] == "http://127.0.0.1:8765/verification"
    assert engine["INTERNIQ_INLINE_WORKER"] == "0"
    assert engine["INTERNIQ_RUNTIME_MODE"] == "production"
    assert web["INTERNIQ_BACKEND_API_KEY"] == engine["INTERNIQ_BACKEND_API_KEY"]
    assert engine["INTERNIQ_ALLOWED_ORIGINS"] == "http://127.0.0.1:5678"
