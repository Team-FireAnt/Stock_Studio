-- 지식 그래프의 두 스키마 (관계 명세 3절). 여러 번 돌려도 된다.
--   원본: 받은 그대로 둔다. 수집기만 쓰고, 지우지 않는다.
--   지식: 원본에서 만든 것이다. 규칙이 바뀌면 이것만 통째로 다시 만든다.
-- 돌리는 방법: KG 폴더에서 python -m knowledge_graph.load_sample

CREATE SCHEMA IF NOT EXISTS 원본;
CREATE SCHEMA IF NOT EXISTS 지식;
