FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 CC_DATA_DIR=/var/lib/context-compiler
COPY backend ./backend
COPY scripts ./scripts
COPY samples ./samples
COPY benchmarks ./benchmarks
RUN python -m pip install --no-cache-dir pip==26.3 \
    && python -m pip install --no-cache-dir -e ./backend && python scripts/prepare_tokenizer.py \
    && groupadd --system compiler && useradd --system --gid compiler compiler \
    && mkdir -p /var/lib/context-compiler && chown compiler:compiler /var/lib/context-compiler \
    && chmod -R a+rX /app/.cache
USER compiler
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
