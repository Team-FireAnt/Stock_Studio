# 재생기와 장중 1분봉 서버. 코드를 바꾸면 다시 빌드한다: docker compose up -d --build
# 먼저 저장소 맨 위 폴더에서 VM 이미지를 만들어야 한다: docker build -t alchemy-vm alchemy/vm
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY candles.py history.py live.py loaders.py messages.py orderbook.py ranking.py relations.py replay.py replay_test.html strategy.py strategy_live.py strategy_requests.py stored_candles.py ./
COPY --from=alchemy-vm /alchemy-vm /usr/local/bin/
USER nobody
CMD ["python", "replay.py", "--source", "server", "--host", "0.0.0.0"]
