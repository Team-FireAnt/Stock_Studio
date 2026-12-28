# 재생기와 장중 1분봉 서버. 코드를 바꾸면 다시 빌드한다: docker compose up -d --build
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY candles.py history.py live.py messages.py orderbook.py relations.py replay.py replay_test.html ./
USER nobody
CMD ["python", "replay.py", "--source", "server", "--host", "0.0.0.0"]
