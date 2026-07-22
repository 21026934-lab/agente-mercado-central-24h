FROM python:3.11-slim

WORKDIR /app

# Dependencias del sistema necesarias para compilar algunas librerías (chromadb usa sqlite/onnxruntime)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

# La app descarga los documentos y construye/actualiza el índice vectorial al arrancar.
# Los datos (docs/, chroma_db/, logs.jsonl) se guardan en un volumen para persistir
# entre reinicios del contenedor.
VOLUME ["/app/docs", "/app/chroma_db"]

EXPOSE 8080

ENV PORT=8080

CMD ["python", "app.py"]
