# 테스트 서버

개인 PC에서 켜서 VM을 시험하는 그래프 서버다. 진짜 서버와 같은 프로그램이고, **관계만 모두 지어냈다.** 묻는 방법은 [vm-guide.md](../../vm-guide.md)에 있다.

Docker가 필요하다. 처음에는 빌드하느라 몇 분 걸린다. 저장소 맨 위 폴더에서:

```bash
docker compose -f knowledge_graph/graph_server/test_server/docker-compose.yml up -d --build
```

- 접속 주소: `redis://127.0.0.1:6379`
- 6379를 이미 쓰고 있으면 앞에 `GRAPH_PORT=6390`처럼 다른 번호를 넣는다. PowerShell에서는 `$env:GRAPH_PORT = "6390"`을 먼저 친다.
- 끄기: 위 명령의 `up -d --build`를 `down`으로 바꾼다.

## 정답 표

[answers.tsv](answers.tsv)에 질문과 답, 그 답이 나오는 이유가 있다. 만료, 해지, 종료일과 사는 회사의 정정, 장중 공시가 들어 있다. `EVIDENCE`의 답은 보기 쉽게 JSON으로 풀어 적었다. 실제로는 JSON 글자의 목록이 온다.

`SUPPLIERS 000660`의 답은 `alchemy/examples/supplier/README.md`의 표와 같다. 단, 그 예제의 경쟁사, 테마, 지분은 이 서버에 없다.
