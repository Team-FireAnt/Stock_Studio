#!/bin/sh
# 모든 종목의 공급사와 고객사를 파이썬과 그래프 서버(Rust)로 구해 비교한다.
# 읽기만 한다. extract를 돌린 뒤에 실행한다: sh compare.sh
set -eu
cd "$(dirname "$0")"

# 데이터 시작 전, 해마다 하루, 지금
times="1400000000 1433084400 1464706800 1496242800 1527778800 1559314800
1590937200 1622473200 1654009200 1685545200 1717167600 1748703600 $(date +%s)"

sudo docker compose run --rm -T --entrypoint python extract \
    -m knowledge_graph.supply.print_answers \
    /data/disclosures.jsonl /data/companies.jsonl $times > data/python.tsv
sudo docker compose run --rm -T graph-server --all $times > data/server.tsv

# 둘 다 비어 있으면 같다고 나오므로 먼저 막는다.
[ -s data/python.tsv ] || { echo "error: 파이썬 답이 비어 있음"; exit 1; }
if cmp -s data/python.tsv data/server.tsv; then
    echo "모두 같음: $(wc -l < data/server.tsv)줄 비교"
    echo "공급사나 고객사가 있는 줄: $(awk -F '\t' \
        '$3 $4 != "" && $3 != "null"' data/server.tsv | wc -l)"
else
    echo "다른 줄이 있음 (< 파이썬, > 서버)"
    diff data/python.tsv data/server.tsv | head -20
    exit 1
fi
