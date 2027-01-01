# 서버에서 market_data와 app의 프로그램을 돌리는 이미지. 무엇을 돌릴지는 켤 때 적는다.
#   docker build -t stock-backend Backend
#   docker run --rm stock-backend python -m market_data.old_bars --help
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 STOCKSTUDIO_VAR=/var/lib/stock-studio
WORKDIR /app/Backend
COPY . .
# 설정이 폴더의 자리로 저장소의 맨 위를 찾으므로, 다른 곳에 복사하지 않고 이 폴더를 그대로 쓴다(-e).
RUN pip install --no-cache-dir -e . && install -d -o nobody -g nogroup "$STOCKSTUDIO_VAR"
VOLUME /var/lib/stock-studio
USER nobody
