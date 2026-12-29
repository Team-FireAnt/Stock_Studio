#!/bin/sh
# 켜져 있는 시세 서버와 VM이 맞게 도는지 본다. 데이터베이스는 읽기만 한다. 1~2분 걸린다.
#   sudo sh check.sh
HERE=$(cd "$(dirname "$0")" && pwd)
RESULT=0
echo "=== VM 확인 ==="
docker exec -i stock-replay python - < "$HERE/check_vm.py" || RESULT=1
docker exec -i stock-replay python - < "$HERE/check_server.py" || RESULT=1
exit $RESULT
