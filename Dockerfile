# Shipwreck web app: humans play the benchmark engine in the browser.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY tradewinds ./tradewinds
COPY results ./results
RUN pip install --no-cache-dir -e ".[web]"
ENV SHIPWRECK_DATA=/data
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "tradewinds.web.server:app", "--host", "0.0.0.0", "--port", "8000"]
