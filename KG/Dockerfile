# 서버에서 그래프 프로그램을 돌리는 이미지. 무엇을 돌릴지는 켤 때 적는다.
# 저장소의 맨 위에서 만든다: docker build -f KG/Dockerfile -t stock-kg .
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app/KG
COPY DB/postgres/kg /app/DB/postgres/kg
COPY Backend/shared /app/Backend/shared
COPY KG /app/KG
# 설정이 폴더의 자리로 저장소의 맨 위를 찾으므로, 다른 곳에 설치하지 않고 이 폴더를 그대로 쓴다(-e).
RUN pip install --no-cache-dir -e . && install -d -o nobody -g nogroup /app/KG/var
VOLUME /app/KG/var
USER nobody
