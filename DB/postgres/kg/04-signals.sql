-- 약속을 DB가 지키게 하는 것과, 새로 들어오면 바로 알리는 것.

-- 옛 기록을 고치거나 지우지 못한다. 규칙이 바뀌어 통째로 다시 만드는 묶음에서만
-- SET LOCAL knowledge_graph.rebuild = 'on' 이라고 밝히고 지운다.
CREATE OR REPLACE FUNCTION 지식.refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('knowledge_graph.rebuild', true) = 'on' AND TG_OP <> 'UPDATE' THEN
        RETURN NULL;
    END IF;
    RAISE EXCEPTION '%.%: expected only new rows but got %', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP;
END
$$;

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY[
        'changes', 'event_kinds', 'relation_kinds', 'methods', 'parameters', 'companies', 'themes',
        'events', 'issues', 'event_sources', 'event_links', 'relations', 'event_scores',
        'article_decisions', 'ai_answers', 'coverage', 'trading_gaps', 'experiments'
    ] LOOP
        EXECUTE format(
            'CREATE OR REPLACE TRIGGER refuse_change BEFORE UPDATE OR DELETE OR TRUNCATE ON 지식.%I
             FOR EACH STATEMENT EXECUTE FUNCTION 지식.refuse_change()', name);
    END LOOP;
END
$$;

-- 번호가 가리키는 표에 그 줄이 반드시 있어야 한다. 묶음이 끝날 때 확인한다.
CREATE OR REPLACE FUNCTION 지식.check_changed_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    is_found boolean;
BEGIN
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM 지식.%I WHERE seq = $1)', NEW."table")
        INTO is_found USING NEW.seq;
    IF NOT is_found THEN
        RAISE EXCEPTION '지식.changes %: expected a row in 지식.% but found none', NEW.seq, NEW."table";
    END IF;
    RETURN NULL;
END
$$;

DROP TRIGGER IF EXISTS check_changed_row ON 지식.changes;
CREATE CONSTRAINT TRIGGER check_changed_row AFTER INSERT ON 지식.changes
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION 지식.check_changed_row();

-- 새 번호가 생기면 그래프 서버에, 새 원본이나 AI의 답이 들어오면 읽는 프로그램에 알린다.
CREATE OR REPLACE FUNCTION 지식.tell_new_rows() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify(TG_ARGV[0], TG_TABLE_NAME);
    RETURN NULL;
END
$$;

CREATE OR REPLACE TRIGGER tell_new_rows AFTER INSERT ON 지식.changes
    FOR EACH STATEMENT EXECUTE FUNCTION 지식.tell_new_rows('knowledge_graph_changes');

CREATE OR REPLACE TRIGGER tell_new_rows AFTER INSERT ON 지식.ai_answers
    FOR EACH STATEMENT EXECUTE FUNCTION 지식.tell_new_rows('knowledge_graph_sources');

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['articles', 'article_bodies', 'disclosures', 'holders', 'theme_members'] LOOP
        EXECUTE format(
            'CREATE OR REPLACE TRIGGER tell_new_rows AFTER INSERT OR UPDATE ON 원본.%I
             FOR EACH STATEMENT EXECUTE FUNCTION 지식.tell_new_rows(''knowledge_graph_sources'')', name);
    END LOOP;
END
$$;
