"""백테스트를 뒤에서 돌리고 결과를 보관한다. 서버를 껐다 켜도 결과는 남는다."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from typing import Any

from ..db import patient
from ..market import rules
from ..saved import Saved
from . import backtest, views
from .lab import Lab, Plan, why_stopped

log = logging.getLogger("stock-studio.engine")

SCHEMA = """
CREATE TABLE IF NOT EXISTS backtests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, strategy_id INTEGER, created INTEGER NOT NULL,
    status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', request TEXT NOT NULL, frozen TEXT NOT NULL,
    source TEXT NOT NULL, summary TEXT, result TEXT
);
"""
SHOWN = 100
CUT_OFF = "서버가 꺼져서 끝까지 돌리지 못했어요. 다시 돌려 주세요."


class Cancelled(Exception):
    """사용자가 지웠거나 서버가 꺼진다."""


@dataclass(slots=True)
class Job:
    progress: float = 0.0
    cancelled: bool = False
    error: str = ""  # 멈춘 까닭. 이것을 저장하면 Job 은 지운다

    def report(self, progress: float) -> None:
        if self.cancelled:
            raise Cancelled
        self.progress = progress


class BacktestJobs:
    def __init__(self, saved: Saved, lab: Lab):
        self._saved = saved
        self._lab = lab
        self._jobs: dict[int, Job] = {}
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="backtest")
        saved.init(SCHEMA)
        saved.run("UPDATE backtests SET status = 'failed', error = ? WHERE status = 'running'", (CUT_OFF,))

    def start(self, name: str, request: dict[str, Any], plan: Plan) -> int:
        """시작하고 번호를 바로 돌려준다. frozen 은 디버거가 똑같이 다시 돌릴 때 쓴다."""
        frozen = {"days": [str(d) for d in plan.days], "until": plan.until, "limits": asdict(plan.limits)}
        new = self._saved.run(
            "INSERT INTO backtests (status, name, strategy_id, created, request, frozen, source)"
            " VALUES ('running', ?, ?, ?, ?, ?, ?)",
            (name, request.get("strategy_id"), int(rules.now()), _json(request), _json(frozen), plan.program.source))
        self._jobs[new] = Job()
        self._pool.submit(self._run, new, plan)
        return new

    def _run(self, backtest_id: int, plan: Plan) -> None:
        job = self._jobs[backtest_id]
        try:
            with patient():
                result = backtest.run(self._lab, plan, job.report)
            self._saved.run("UPDATE backtests SET status = 'done', summary = ?, result = ? WHERE id = ?",
                            (_json(result["summary"]), _json(result), backtest_id))
        except Cancelled:
            log.info("백테스트 %d번을 멈췄습니다", backtest_id)
        except Exception as e:
            log.exception("백테스트 %d번을 돌리다가 오류가 났습니다", backtest_id)
            job.error = why_stopped(e)
            # 디스크가 가득 차서 이것도 적지 못하면 여기서 끝나고, 남아 있는 Job 이 까닭을 보여 준다
            self._saved.run("UPDATE backtests SET status = 'failed', error = ? WHERE id = ?", (job.error, backtest_id))
        del self._jobs[backtest_id]

    def rows(self) -> list[dict[str, Any]]:
        """types.ts 의 BacktestRow 목록, 최신부터."""
        out = []
        for r in self._saved.rows("SELECT id, name, strategy_id, created, status, request, summary FROM backtests"
                                  " ORDER BY id DESC LIMIT ?", (SHOWN,)):
            request = json.loads(r.pop("request"))
            job = self._jobs.get(r["id"])
            out.append(r | {"status": _status(r, job), "progress": _progress(r, job), "from": request["from"],
                            "to": request["to"], "summary": _summary(_parsed(r["summary"]))})
        return out

    def get(self, backtest_id: int) -> dict[str, Any] | None:
        """types.ts 의 Backtest."""
        row = self._row(backtest_id)
        if row is None:
            return None
        keys = ("id", "name", "strategy_id", "created", "source")
        result, job = _parsed(row["result"]), self._jobs.get(backtest_id)
        return {k: row[k] for k in keys} | {
            "status": _status(row, job), "progress": _progress(row, job), "error": job.error if job else row["error"],
            "request": json.loads(row["request"]),
            "result": result and result | {"summary": _summary(result["summary"]),
                                           "orders": [views.stored_order(o) for o in result["orders"]]}}

    def frozen(self, backtest_id: int) -> dict[str, Any]:
        """그때 쓴 날짜, 시세의 끝, 거래 헌법."""
        return json.loads(self._row(backtest_id)["frozen"])

    def delete(self, backtest_id: int) -> None:
        self._saved.run("DELETE FROM backtests WHERE id = ?", (backtest_id,))
        if job := self._jobs.get(backtest_id):
            job.cancelled = True

    def forget_after(self, t: int) -> None:
        """t(초) 뒤에 돌린 것을 지운다. 시계를 되돌려 켜면 그것들은 앞으로 일어날 일이 되기 때문이다."""
        self._saved.run("DELETE FROM backtests WHERE created > ?", (t,))

    def last_of(self, strategy_id: int) -> dict[str, Any] | None:
        """이 전략의 마지막 백테스트. 이제 읽을 수 없는 날의 시세로 돌린 것은 지금의 성적으로 보이지 않게 뺀다."""
        stored = self._lab.stored_days()
        row = stored and self._saved.one(
            "SELECT id, summary FROM backtests WHERE strategy_id = ? AND status = 'done'"
            " AND json_extract(request, '$.from') >= ? ORDER BY id DESC LIMIT 1", (strategy_id, stored[0].isoformat()))
        if not row:
            return None
        summary = json.loads(row["summary"])
        return {"id": row["id"], "return_pct": summary["return_pct"], "trades": summary["trades"]}

    def close(self) -> None:
        """돌던 것을 버린다. DB 의 대답을 1분까지 기다리고 있을 수 있어서 끝나기를 기다리지 않는다."""
        for job in list(self._jobs.values()):
            job.cancelled = True
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _row(self, backtest_id: int) -> dict[str, Any] | None:
        return self._saved.one("SELECT * FROM backtests WHERE id = ?", (backtest_id,))


def _status(row: dict[str, Any], job: Job | None) -> str:
    return "failed" if job and job.error else row["status"]


def _progress(row: dict[str, Any], job: Job | None) -> float:
    return round(job.progress, 3) if job else float(row["status"] == "done")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _parsed(text: str | None) -> Any:
    return json.loads(text) if text else None


def _summary(kept: dict[str, Any] | None) -> dict[str, Any] | None:
    """가장 많이 떨어졌던 때를 적기 전에 돌린 백테스트에는 그 칸이 없다. 다시 돌리지 않고 모른다고 답한다."""
    return kept and {"mdd_t": None} | kept
