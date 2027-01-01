import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { useNavigate } from "react-router";
import { Link } from "@/components/link";
import { Icon } from "@/components/Icon";
import { classes, Empty, Loaded } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { agoLabel } from "@/lib/clock";
import { setQueryData } from "@/lib/query";
import { showToast } from "@/lib/toast";
import type { Strategy } from "@/lib/types";
import { KEYS } from "@/lib/user-socket";
import { removeStrategy } from "@/pages/strategies/shared";
import { useStrategies } from "@/strategy/live";
import { OnOff, StrategyAbout } from "@/strategy/OnOff";
import { RunDialog } from "@/strategy/RunDialog";
import { moveTo, placeAt } from "./reorder";

async function saveOrder(next: Strategy[], before: Strategy[]): Promise<void> {
  if (next === before) return;
  setQueryData<{ strategies: Strategy[] }>(KEYS.strategies, { strategies: next });
  try {
    await api.put("/api/strategies/order", { ids: next.map((strategy) => strategy.id) });
  } catch (error) {
    setQueryData<{ strategies: Strategy[] }>(KEYS.strategies, { strategies: before });
    showToast(reasonOf(error), "bad");
  }
}

/** 내 전략의 목록. 놓인 자리가 곧 순서다(FE-MY-05). */
export function StrategyList() {
  const { strategies, query } = useStrategies();
  const [running, setRunning] = useState<Strategy | null>(null);
  const [dragged, setDragged] = useState<{ id: number; order: Strategy[] } | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const shown = dragged?.order ?? strategies;

  const drag = (strategy: Strategy) => (event: PointerEvent<HTMLButtonElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const { pointerId } = event;
    let order = strategies;
    setDragged({ id: strategy.id, order });
    const move = (moved: globalThis.PointerEvent) => {
      if (moved.pointerId !== pointerId) return;
      const from = order.findIndex((item) => item.id === strategy.id);
      const middles = [...list.current!.children].flatMap((row, index) => {
        const { top, height } = row.getBoundingClientRect();
        return index === from ? [] : [top + height / 2];
      });
      const next = moveTo(order, from, placeAt(moved.clientY, middles));
      if (next !== order) setDragged({ id: strategy.id, order: (order = next) });
    };
    const end = (ended: globalThis.PointerEvent) => {
      if (ended.pointerId !== pointerId) return;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      setDragged(null);
      if (ended.type === "pointerup") void saveOrder(order, strategies);
    };
    // 손잡이에 붙이지 않는다. 줄이 자리를 바꾸면 브라우저가 손잡이에서 포인터를 놓는다.
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  };
  const press = (index: number) => (event: KeyboardEvent) => {
    const step = event.key === "ArrowUp" ? -1 : event.key === "ArrowDown" ? 1 : 0;
    if (!step) return;
    event.preventDefault();
    void saveOrder(moveTo(strategies, index, index + step), strategies);
  };

  return (
    <section className="card card-pad">
      <div className="card-head"><h2>내 전략</h2><span className="muted small-text">끌어서 순서를 바꿔요</span><span className="grow" /><Link className="button small" to="/strategies/new"><Icon name="plus" size={16} /> 추가</Link></div>
      <Loaded query={query} rows={5}>
        {() => (shown.length === 0 ? <Empty title="아직 전략이 없어요" icon="code" action={<Link className="button primary small" to="/strategies/new">전략 만들기</Link>}>빈 전략이나 예제에서 시작해 보세요. 공유받은 전략도 여기에 모여요.</Empty> : (
          <ul ref={list} className="strategy-rows">
            {shown.map((strategy, index) => <Row key={strategy.id} strategy={strategy} dragging={dragged?.id === strategy.id} onRun={setRunning} onDrag={drag(strategy)} onKey={press(index)} />)}
          </ul>
        ))}
      </Loaded>
      {running && <RunDialog strategy={running} onClose={() => setRunning(null)} />}
    </section>
  );
}

function Row({ strategy, dragging, onRun, onDrag, onKey }: {
  strategy: Strategy; dragging: boolean; onRun: (strategy: Strategy) => void; onDrag: (event: PointerEvent<HTMLButtonElement>) => void; onKey: (event: KeyboardEvent) => void;
}) {
  const navigate = useNavigate();
  return (
    <li className={classes(dragging && "dragging")}>
      <button type="button" className="icon-button drag-handle" aria-label={`${strategy.name} 자리 옮기기. 위아래 화살표로 옮겨요`} title="끌어서 옮겨요" onPointerDown={onDrag} onKeyDown={onKey}><Icon name="drag" size={18} /></button>
      <Link to={`/strategies/${strategy.id}`} className="grow">
        <strong className="ellipsis">{strategy.name}</strong>
        <span className="row"><StrategyAbout source={strategy.source} /><small className="muted">{agoLabel(strategy.updated)}에 고침</small></span>
      </Link>
      <OnOff strategy={strategy} onRun={onRun} />
      <button type="button" className="button small" onClick={() => void navigate(`/strategies/${strategy.id}/share`)}>공유</button>
      <button type="button" className="icon-button" aria-label={`${strategy.name} 지우기`} title="지우기" onClick={() => void removeStrategy(strategy)}><Icon name="trash" size={17} /></button>
    </li>
  );
}
