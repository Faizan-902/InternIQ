FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ENV=production \
    INTERNIQ_INLINE_WORKER=0 \
    OMP_NUM_THREADS=1 \
    HF_HOME=/opt/interniq-models \
    PORT=8000

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY agent ./agent
COPY backend ./backend
COPY tools ./tools
COPY eval ./eval
COPY pyproject.toml ./

# The runtime loader is offline-only. Populate the immutable, reviewed model
# revision during image construction, and verify that its files load offline.
RUN python -c "from sentence_transformers import SentenceTransformer; from tools.ranker import EMBEDDING_MODEL_NAME, EMBEDDING_MODEL_REVISION; SentenceTransformer(EMBEDDING_MODEL_NAME, revision=EMBEDDING_MODEL_REVISION, trust_remote_code=False, device='cpu'); m=SentenceTransformer(EMBEDDING_MODEL_NAME, revision=EMBEDDING_MODEL_REVISION, local_files_only=True, trust_remote_code=False, device='cpu'); assert m.get_sentence_embedding_dimension() == 384"

RUN mkdir -p /data
ENV SQLITE_DB_PATH=/data/interniq_app.db

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
