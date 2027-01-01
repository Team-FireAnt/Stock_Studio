# 서버 B의 서비스 이미지 둘. 저장소의 맨 위에서 만든다(up_b.sh가 한다).
#   docker build -f Backend/deploy/service.Dockerfile --target app -t stock-service .   서비스 서버, 전략 실행, 백테스트
#   docker build -f Backend/deploy/service.Dockerfile --target web -t stock-web .       화면과, 주소마다 알맞은 서버로 보내는 문
FROM rust:1-slim-bookworm AS alchemy
WORKDIR /app/Alchemy
COPY Alchemy .
RUN cargo build --release --locked --workspace --bins

FROM node:22-slim AS screen
WORKDIR /app/Frontend
COPY Frontend/package.json Frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit --loglevel=error
COPY Frontend .
COPY Alchemy/browser /app/Alchemy/browser
RUN npm run build

FROM python:3.14-slim-bookworm AS app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 STOCKSTUDIO_VAR=/var/lib/stock-studio
WORKDIR /app/Backend
COPY Backend .
RUN pip install --no-cache-dir -e . && install -d -o nobody -g nogroup "$STOCKSTUDIO_VAR"
COPY DB/postgres/app /app/DB/postgres/app
COPY Alchemy/guide /app/Alchemy/guide
COPY Alchemy/examples /app/Alchemy/examples
COPY --from=alchemy /app/Alchemy/target/release/alchemy-compiler /app/Alchemy/target/release/alchemy-vm /app/Alchemy/target/release/
VOLUME /var/lib/stock-studio
USER nobody

FROM nginx:1.28-alpine AS web
COPY Backend/deploy/web.conf /etc/nginx/conf.d/default.conf
COPY --from=screen /app/Frontend/dist /usr/share/nginx/html
