#!/bin/bash
# 서버 A에서 돌린다. 그래프에 쓸 자료를 받고, 서버 B의 그래프 DB에 넣는다.
#   on_a.sh accounts          실적(다중회사 주요계정)을 2015년부터 받기. 뒤에서 돈다
#   on_a.sh events            지난 주요사항보고서 내용 받기. 뒤에서 돈다
#   on_a.sh rest              실적에 이어 지난 주요사항보고서, 공시 원문을 차례로 받기. 하루 몫을 다 쓰면 다음 날 이어서 받는다
#   on_a.sh naver             정해 둔 30개 회사의 지난 네이버 기사 받기
#   on_a.sh naver-words       같은 회사를 "수주", "소송" 같은 낱말과 함께 찾아 더 받기
#   on_a.sh refill            ClickHouse에 못 넣고 파일로 남은 네이버 기사를 다시 넣기
#   on_a.sh file              받은 실적을 파일로 내보내기
#   on_a.sh night             테마와 LS 뉴스 본문을 지금 한 번 받고, 날마다 23:40에 받게 켜기
#   on_a.sh keep-news         LS 뉴스 제목이 20일 뒤 지워지지 않게 하기
#   on_a.sh graph 서버B주소   공시, 뉴스, 테마를 그래프 DB에도 따로 넣기. on_b.sh를 먼저 돌려 둔다
#   on_a.sh graph off         그래프 DB에 넣기 그만두기
#   on_a.sh evening           저녁 6시 넘어 낸 공시(접수일이 다음 영업일)를 그날 저녁에 받게 고치기
#   on_a.sh evening look      저녁 공시가 그날 들어왔는지 보기
#   on_a.sh evening undo      되돌리기
#   on_a.sh look              모두 잘 도는지 보기
# 시세를 받는 stock-tick-collector는 건드리지 않는다.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BACKEND=$(cd "$HERE/../.." && pwd)
FILE=${FILE:-/opt/stock-team/graph.env}
DART=stock-dart-collector NEWS=stock-news-collector WRITER=stock-graph-writer

field() { docker container inspect -f "$2" "$1" 2>/dev/null; }
sql() { docker exec stock-clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --database stock --query "$1"' _ "$1" </dev/null; }
image=$(field $DART '{{.Config.Image}}') || { echo "멈춤: $DART 를 찾지 못함. 서버 A에서 돌려 주세요."; exit 1; }
net=$(field stock-clickhouse '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' | cut -d' ' -f1)
[ -n "$net" ] || { echo "멈춤: stock-clickhouse를 찾지 못함"; exit 1; }
CODE=$(field $DART '{{range .Mounts}}{{if eq .Destination "/app/collector"}}{{.Source}}{{end}}{{end}}')
[ -f "$CODE/dart_collector/writer.py" ] || { echo "멈춤: 수집기 코드 폴더를 찾지 못함"; exit 1; }

limits=(--memory 1g --cpus 1 --log-opt max-size=10m --log-opt max-file=3)
old() { # 이름 실행할파일 인자... : 예전 수집기의 이미지와 설정으로 돌린다
  local name=$1 file=$2; shift 2
  docker run "${options[@]}" --name "$name" --network "$net" --volumes-from $DART "${limits[@]}" -e PYTHONPATH=/app/collector \
    -e CLICKHOUSE_HOST="$(docker exec $DART printenv CLICKHOUSE_HOST)" -v "$HERE:/work:ro" -v "$BACKEND/shared/holidays.json:/holidays.json:ro" \
    "$image" python "/work/$file" "$@"
}
past() { # 이름 실행할파일 인자...
  local name=$1; shift
  if [ "$(field "$name" '{{.State.Running}}')" = true ]; then echo "이미 받고 있어요."; docker logs --tail 3 "$name" 2>&1; return; fi
  docker rm "$name" >/dev/null 2>&1
  options=(-d --restart on-failure:5)
  old "$name" "$@" >/dev/null || { echo "멈춤: 켜지 못함"; exit 1; }
  sleep 20
  docker logs --tail 5 "$name" 2>&1 | cut -c1-200
  echo "뒤에서 받고 있어요. 이 창을 닫아도 돼요."
}
give_module() { cp "$BACKEND/market_data/graph_outbox.py" "$CODE/tick_collector/graph_outbox.py"; }

case ${1:-} in
  accounts | events) past "stock-dart-$1" dart_past.py "$1" ;;
  rest)
    for name in stock-dart-accounts stock-dart-events; do
      [ "$(field $name '{{.State.Running}}')" = true ] && { echo "멈춤: 아직 $name 이 받고 있어요. 끝난 뒤에 다시 돌려 주세요."; docker logs --tail 2 $name 2>&1; exit 1; }
    done
    past stock-dart-rest dart_past.py accounts events documents ;;
  naver) past stock-news-past news_past.py ;;
  naver-words) past stock-news-words news_past.py 수주 공급계약 투자 인수 실적 소송 ;;
  refill)
    options=(--rm)
    old stock-news-refill news_past.py --refill
    sql "SELECT 'ClickHouse의 네이버 기사', uniqExact(link) FROM news_articles" ;;
  file)
    out=/opt/stock-team/accounts.jsonl.gz
    sql "SELECT corp_code, bsns_year, reprt_code, data FROM dart_details FINAL WHERE api = 'fnlttMultiAcnt' ORDER BY corp_code, bsns_year, reprt_code FORMAT JSONEachRow" | gzip > "$out" || exit 1
    echo "$out ($(zcat "$out" | wc -l)줄, $(du -h "$out" | cut -f1))" ;;
  night)
    give_module
    docker rm -f stock-ls-night >/dev/null 2>&1
    options=(-d --restart unless-stopped)
    old stock-ls-night ls_night.py --now >/dev/null || { echo "멈춤: 켜지 못함"; exit 1; }
    sleep 30; docker logs --tail 5 stock-ls-night 2>&1 | cut -c1-200
    echo "뒤에서 받고 있어요. 테마는 5분쯤, 본문은 1초에 한 건씩 받아요. 이 창을 닫아도 되고, 'on_a.sh look'으로 볼 수 있어요." ;;
  keep-news)
    sql "ALTER TABLE ls_news REMOVE TTL" || exit 1
    if sql "SHOW CREATE TABLE ls_news" | grep -q TTL; then echo "멈춤: 아직 지우게 되어 있어요."; exit 1; fi
    echo "이제 지우지 않아요. 지금 $(sql "SELECT count() FROM ls_news")건, 가장 오래된 것 $(sql "SELECT min(recv_ts) FROM ls_news")" ;;
  graph)
    if [ "${2:-}" = off ]; then
      docker rm -f $WRITER >/dev/null 2>&1
      python3 "$HERE/patch_collector.py" "$CODE" undo && docker restart $DART $NEWS >/dev/null && echo "그래프 DB에 넣기를 그만뒀어요. ClickHouse에는 그대로 들어가요."
      exit
    fi
    if [ -n "${2:-}" ]; then
      [[ $2 =~ ^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)[0-9.]+$ ]] || { echo "멈춤: 서버 B의 내부 주소를 적어 주세요."; exit 1; }
      # 붙여 넣을 때 딸려 온 빈 줄은 건너뛴다
      while [ -z "${PGPASSWORD:-}" ]; do read -rsp "서버 B의 graph-writer.env에서 PGPASSWORD= 뒤의 글자: " PGPASSWORD || { echo "멈춤: 비밀번호를 받지 못함"; exit 1; }; echo; done
      (umask 077 && printf 'PGHOST=%s\nPGPORT=%s\nPGUSER=graph_writer\nPGPASSWORD=%s\nPGDATABASE=%s\n' "$2" "${PGPORT:-5432}" "$PGPASSWORD" "${PGDATABASE:-stockstudio_kg}" > "$FILE")
    fi
    [ -s "$FILE" ] || { echo "멈춤: 처음에는 서버 B의 내부 주소를 함께 적어 주세요."; exit 1; }
    echo "1) 이미지 만들기 (1~3분)"
    docker build -q -t stock-backend "$BACKEND" >/dev/null || { echo "멈춤: 이미지를 만들지 못함. 바꾼 것은 없어요."; exit 1; }
    CLICKHOUSE_USER=$(docker exec stock-clickhouse printenv CLICKHOUSE_USER) CLICKHOUSE_PASSWORD=$(docker exec stock-clickhouse printenv CLICKHOUSE_PASSWORD)
    export CLICKHOUSE_USER CLICKHOUSE_PASSWORD
    writer=(--network "$net" --user 0 "${limits[@]}" --env-file "$FILE" -e CLICKHOUSE_HOST=stock-clickhouse -e CLICKHOUSE_PORT=8123 -e CLICKHOUSE_DB=stock
      -e CLICKHOUSE_USER -e CLICKHOUSE_PASSWORD -e GRAPH_OUTBOXES=/outbox:/var/lib/stock-studio/graph-outbox
      -v "$CODE/graph_outbox:/outbox" -v stock-studio:/var/lib/stock-studio -v stock-graph-writer:/state -v "$HERE:/work:ro")
    echo "2) 그래프 DB에 붙어 보기"
    mkdir -p "$CODE/graph_outbox"
    docker run --rm "${writer[@]}" stock-backend python /work/graph_writer.py --counts || { echo "멈춤: 그래프 DB에 붙지 못함. 보안 그룹, 내부 주소, 비밀번호를 보고, 서버 B에서 on_b.sh를 다시 돌려 주세요. 수집기는 바꾸지 않았어요."; rmdir "$CODE/graph_outbox" 2>/dev/null; exit 1; }
    echo "3) 공시와 뉴스 수집기가 따로 내놓게 고치기"
    give_module
    python3 "$HERE/patch_collector.py" "$CODE" || exit 1
    docker run --rm --user 0 -v stock-studio:/v stock-backend sh -c 'mkdir -p /v/graph-outbox && chown nobody:nogroup /v/graph-outbox'
    docker restart $DART $NEWS >/dev/null || exit 1
    docker rm -f $WRITER >/dev/null 2>&1
    docker run -d --name $WRITER --restart unless-stopped "${writer[@]}" stock-backend python /work/graph_writer.py >/dev/null || exit 1
    sleep 30
    for name in $DART $NEWS $WRITER; do echo "-- $name | $(docker ps -a --filter "name=^$name$" --format '{{.Status}}')"; docker logs --since 1m --tail 4 $name 2>&1 | cut -c1-200; done
    echo "지난 것은 뒤에서 넣고 있어요. 'on_a.sh look'으로 볼 수 있어요." ;;
  evening)
    case ${2:-} in
      undo) python3 "$HERE/patch_evening.py" "$CODE" undo && docker restart $DART >/dev/null && echo "저녁 공시를 예전처럼 접수일에 받아요."; exit ;;
      look)
        docker logs --since 24h $DART 2>&1 | grep '접수일이' | tail -5 | cut -c1-200
        echo "접수일보다 먼저 받은 공시 (접수일, 건수, 처음 받은 때, 마지막 받은 때)"
        sql "SELECT rcept_dt, count(), min(recv_ts), max(recv_ts) FROM dart_disclosures FINAL WHERE rcept_dt >= today() - 7 AND toDate(recv_ts) < rcept_dt GROUP BY rcept_dt ORDER BY rcept_dt"
        sql "SELECT recv_ts, rcept_no, corp_name, report_nm FROM dart_disclosures FINAL WHERE rcept_dt >= today() - 7 AND toDate(recv_ts) < rcept_dt AND report_nm LIKE '%주요사항보고서%' ORDER BY recv_ts DESC LIMIT 5"
        exit ;;
    esac
    options=(--rm)
    old stock-dart-evening-check evening_check.py || { echo "바꾼 것은 없어요."; exit 1; }
    python3 "$HERE/patch_evening.py" "$CODE" || exit 1
    docker restart $DART >/dev/null || exit 1
    sleep 20
    docker ps -a --filter "name=^$DART$" --format '{{.Names}} | {{.Status}}'
    docker logs --since 1m --tail 5 $DART 2>&1 | cut -c1-200 ;;
  look)
    docker ps -a --format '{{.Names}} | {{.Status}}' | grep -E 'stock-(dart|news|ls-night|graph-writer)'
    for name in stock-dart-accounts stock-dart-events stock-dart-rest stock-news-past stock-news-words stock-ls-night $WRITER; do docker container inspect $name >/dev/null 2>&1 && { echo "-- $name"; docker logs --tail 4 $name 2>&1 | cut -c1-200; }; done
    echo "그래프 DB에 아직 못 넣은 파일 $(find "$CODE/graph_outbox" -name '*.jsonl' 2>/dev/null | wc -l)개, 읽지 못한 파일 $(find "$CODE/graph_outbox" -name '*.bad' 2>/dev/null | wc -l)개"
    [ "$(field $WRITER '{{.State.Running}}')" = true ] && docker exec $WRITER python /work/graph_writer.py --counts
    sql "SELECT 'ClickHouse의 네이버 기사', uniqExact(link) FROM news_articles UNION ALL SELECT 'ClickHouse의 LS 기사', uniqExact(realkey) FROM ls_news"
    sql "SELECT 'ClickHouse의 ' || api, count(), uniqExact(corp_code) FROM dart_details FINAL WHERE api = 'fnlttMultiAcnt' GROUP BY api"
    docker container inspect stock-ls-night >/dev/null 2>&1 && sql "SELECT 'ClickHouse의 테마', day, uniqExact(theme_code), count() FROM ls_themes FINAL GROUP BY day ORDER BY day DESC LIMIT 3" && sql "SELECT 'ClickHouse의 LS 본문', count() FROM ls_news_bodies FINAL"
    docker container inspect stock-dart-rest >/dev/null 2>&1 && [ "$(sql "EXISTS TABLE dart_documents")" = 1 ] && sql "SELECT 'ClickHouse의 공시 원문 ' || status, count() FROM dart_documents FINAL GROUP BY status"
    true ;;
  *) sed -n '2,18p' "$0"; exit 1 ;;
esac
