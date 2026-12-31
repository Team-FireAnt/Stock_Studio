-- 사람이 고른 것에는 누가, 왜 골랐는지 적는다(명세 5.3, 7.7).
-- approved_by가 비어 있으면 프로그램이 넣은 줄이다. 새 사건 종류의 reason은 있던 종류가 안 맞는 이유다.

ALTER TABLE 지식.event_kinds ADD COLUMN IF NOT EXISTS reason text;
ALTER TABLE 지식.event_kinds ADD COLUMN IF NOT EXISTS approved_by text;
ALTER TABLE 지식.relation_kinds ADD COLUMN IF NOT EXISTS reason text;
ALTER TABLE 지식.relation_kinds ADD COLUMN IF NOT EXISTS approved_by text;
