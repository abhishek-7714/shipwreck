# Shipwreck web game: self-contained (frozen engine copy + leaderboard snapshot). Build from this folder:
#   docker build -t shipwreck-web web/ && docker run -p 8000:8000 -v shipwreck-data:/data shipwreck-web
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server ./server
COPY static ./static
COPY data ./data
ENV SHIPWRECK_DATA=/data/games
EXPOSE 8000
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000"]
