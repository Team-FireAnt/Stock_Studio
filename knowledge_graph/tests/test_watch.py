import pytest

from knowledge_graph.supply.errors import SupplyError


def test_v35_error_does_not_stop_the_program(monkeypatch, capsys):
    pytest.importorskip("psycopg")
    from knowledge_graph.supply import watch

    for name in ("URL", "USER", "PASSWORD"):
        monkeypatch.setenv(f"CLICKHOUSE_{name}", "x")
    monkeypatch.setenv("GRAPH_DATABASE_URL", "x")
    monkeypatch.setattr(watch.time, "sleep", lambda _: None)
    answers = iter([SupplyError("clickhouse: closed"), None])

    def _follow(*_):
        answer = next(answers, KeyboardInterrupt())
        if answer is not None:
            raise answer

    monkeypatch.setattr(watch, "follow_disclosures", _follow)
    with pytest.raises(KeyboardInterrupt):
        watch.main()
    assert capsys.readouterr().out.count("다시 연결함") == 1
