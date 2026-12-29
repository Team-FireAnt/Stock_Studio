# 관계를 뽑아 PostgreSQL에 저장하는 프로그램. 한 번 돌고 끝난다.
# 공시 뒤 주가를 세는 프로그램(price_reaction)과 같이 움직임을 재는 프로그램(co_movement)도 같이 넣는다.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY __init__.py knowledge_graph/
COPY supply knowledge_graph/supply
COPY price_reaction knowledge_graph/price_reaction
COPY co_movement knowledge_graph/co_movement
COPY trading knowledge_graph/trading
USER nobody
ENTRYPOINT ["python", "-m", "knowledge_graph.supply"]
CMD ["/data/disclosures.jsonl", "/data/companies.jsonl"]
