# 관계를 뽑아 PostgreSQL에 저장하는 프로그램. 한 번 돌고 끝난다.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY __init__.py knowledge_graph/
COPY supply knowledge_graph/supply
COPY trading knowledge_graph/trading
USER nobody
ENTRYPOINT ["python", "-m", "knowledge_graph.supply"]
CMD ["/data/disclosures.jsonl", "/data/companies.jsonl"]
