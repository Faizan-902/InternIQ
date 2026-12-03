FROM ghcr.io/astral-sh/uv:0.11.18@sha256:78bc42400d77b0678ba95765305c826652ed5431f399257271dda681d0318f03 AS uv

FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

ARG TARGETARCH

WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENV=production \
    INTERNIQ_INLINE_WORKER=0 \
    OMP_NUM_THREADS=1 \
    HF_HOME=/opt/interniq-models \
    PORT=8000

COPY requirements.linux-*.lock.txt /tmp/locks/
RUN --mount=type=cache,target=/root/.cache/uv case "$TARGETARCH" in arm64|amd64) \
      UV_LINK_MODE=copy uv pip sync --system --require-hashes --no-build --torch-backend cpu \
        "/tmp/locks/requirements.linux-${TARGETARCH}.lock.txt" ;; \
      *) exit 1 ;; esac

COPY agent ./agent
COPY backend ./backend
COPY tools ./tools
COPY pyproject.toml ./

# The runtime loader is offline-only. Populate the immutable, reviewed model
# revision during image construction, and verify that its files load offline.
RUN python -c "from sentence_transformers import SentenceTransformer; from tools.ranker import EMBEDDING_MODEL_NAME, EMBEDDING_MODEL_REVISION; SentenceTransformer(EMBEDDING_MODEL_NAME, revision=EMBEDDING_MODEL_REVISION, trust_remote_code=False, device='cpu'); m=SentenceTransformer(EMBEDDING_MODEL_NAME, revision=EMBEDDING_MODEL_REVISION, local_files_only=True, trust_remote_code=False, device='cpu'); assert m.get_sentence_embedding_dimension() == 384"

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin interniq \
    && mkdir -p /data \
    && chown -R interniq:interniq /data /opt/interniq-models
ENV SQLITE_DB_PATH=/data/interniq_app.db \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1
USER interniq

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health?strict=true', timeout=3)"

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
