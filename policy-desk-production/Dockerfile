# The desk in a box: same Python, same packages, same search model on every machine.
FROM python:3.13-slim AS base
WORKDIR /app
RUN useradd --create-home desk && chown desk /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
USER desk
# Fetch the search model while building (about 80 MB), so the running desk doesn't need to.
RUN python -c "from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2 as M; M(preferred_providers=['CPUExecutionProvider'])(['hello'])"
COPY --chown=desk . .
RUN mkdir -p private results policy_desk/data/chroma

# Stop here to run the tests inside the box:  docker build --target check .
FROM base AS check
RUN python -m pytest -q

FROM base AS app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["python", "-m", "uvicorn", "web:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
