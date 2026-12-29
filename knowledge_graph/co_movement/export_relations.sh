#!/bin/sh
# PostgreSQL의 관계를 data/relations.jsonl로 꺼낸다. 읽기만 한다.
# 실행: sh co_movement/export_relations.sh
# 가격은 price_reaction/export_prices.sh로 꺼낸다.
set -eu
cd "$(dirname "$0")/.."

# 저장한 순서대로 꺼낸다. known_at이 같으면 나중 줄이 맞기 때문이다.
sudo docker exec -i -e PGTZ=Asia/Seoul graph-postgres \
    psql -U graph -d graph -At > data/relations.jsonl.tmp <<'SQL'
SELECT json_build_object(
    'relation_id', relation_id, 'type', relation_type,
    'from', from_id, 'to', to_id, 'contract_id', contract_id,
    'status', status, 'known_at', known_at, 'valid_until', valid_until,
    'evidence', evidence, 'source_url', source_url)::text
FROM relations
WHERE relation_type = 'supply'
ORDER BY line_no
SQL
mv data/relations.jsonl.tmp data/relations.jsonl
wc -l data/relations.jsonl
