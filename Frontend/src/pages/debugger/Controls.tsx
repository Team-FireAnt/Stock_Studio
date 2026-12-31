import { useEffect, useMemo, useRef, type CSSProperties } from "react";
import { Icon } from "@/components/Icon";
import { classes, Segmented } from "@/components/ui";
import { dayOf, momentLabel, shortDayName, timeLabel } from "@/lib/clock";
import { number, percent, won } from "@/lib/format";
import { createSavedStore, useStore } from "@/lib/store";
import type { Trade } from "@/lib/types";
import { EXIT_LABEL } from "@/strategy/results";
import type { Moments, OrderEvent } from "./replay";

// 봉을 넘기는 단추와 막대, 거래의 세 순간(FE-DBG-03).

type Speed = 1 | 2 | 5;
export const playSpeed = createSavedStore<Speed>("debug:speed", 1);

export interface Walk {
  /** 기간의 첫 봉과 마지막 봉, 멈춘 봉의 자리. */
  first: number; last: number; at: number;
  /** 멈춘 봉이 끝난 시각. */
  t: number;
  playing: boolean;
  go: (at: number) => void;
  play: (on: boolean) => void;
}

export function Controls({ walk, events, next }: { walk: Walk; events: OrderEvent[]; next: number | null }) {
  const { first, last, at, t, playing, go, play } = walk;
  const speed = useStore(playSpeed);
  const ticks = useMemo(() => [...new Set(events.filter((event) => event.kind === "filled").map((event) => Math.round(((event.at - first) / Math.max(1, last - first)) * 500) / 5))], [events, first, last]);
  useKeys(walk);
  return (
    <section className="card debug-controls" aria-label="봉 넘기기">
      <div className="debug-clock"><small>{shortDayName(dayOf(t - 1))}</small><strong>{timeLabel(t)}</strong></div>
      <div className="debug-count"><span><b>{number(at - first + 1)}</b>번째 봉</span><small className="muted">{number(last - first + 1)}개 가운데</small></div>
      <div className="debug-buttons">
        <button type="button" className="icon-button" aria-label="앞의 봉" title="앞의 봉 (←)" disabled={at <= first} onClick={() => go(at - 1)}><StepIcon back /></button>
        <button type="button" className="play-button" aria-label={playing ? "멈추기" : "재생"} title={playing ? "멈추기 (스페이스)" : "재생 (스페이스)"} disabled={at >= last} onClick={() => play(!playing)}><Icon name={playing ? "pause" : "play"} size={20} fill="currentColor" /></button>
        <button type="button" className="icon-button" aria-label="뒤의 봉" title="뒤의 봉 (→)" disabled={at >= last} onClick={() => go(at + 1)}><StepIcon /></button>
      </div>
      <button type="button" className="button small" disabled={next === null} title={next === null ? "이 뒤로는 주문이 없어요" : "다음 주문이나 체결이 있는 봉으로 가요"} onClick={() => next !== null && go(next)}>다음 주문까지</button>
      <div className="debug-slider">
        <input
          type="range" min={first} max={last} value={at} aria-label="기간에서 볼 때" aria-valuetext={`${momentLabel(t)}, ${number(at - first + 1)}번째 봉`}
          style={{ "--done": `${((at - first) / Math.max(1, last - first)) * 100}%` } as CSSProperties} onChange={(event) => go(Number(event.target.value))}
        />
        <span className="debug-ticks" aria-hidden="true">{ticks.map((place) => <i key={place} style={{ left: `${place}%` }} />)}</span>
      </div>
      <div className="debug-speed"><span className="muted">1초에</span><Segmented label="재생 빠르기" value={String(speed)} onChange={(value) => playSpeed.set(Number(value) as Speed)} options={[{ value: "1", label: "1봉" }, { value: "2", label: "2봉" }, { value: "5", label: "5봉" }]} /></div>
    </section>
  );
}

const StepIcon = ({ back }: { back?: boolean }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" style={back ? { transform: "scaleX(-1)" } : undefined}><path d="M6 5.6v12.8c0 .5.5.8.9.5l9.1-6.4c.4-.2.4-.8 0-1L6.9 5.1c-.4-.3-.9 0-.9.5Z" /><rect x="17" y="5" width="2.2" height="14" rx="1" /></svg>
);

/** 왼쪽·오른쪽 화살표로 봉을 넘기고, Home과 End로 기간의 처음과 끝으로 가고, 스페이스로 재생한다. 글자를 쓰거나 다른 것을 고르는 중이면 두지 않는다. */
function useKeys(walk: Walk) {
  const latest = useRef(walk);
  latest.current = walk;
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable], [role=tablist], [role=radiogroup], [role=dialog], .cm-editor")) return;
      const { at, first, last, playing, go, play } = latest.current;
      if (event.key === "ArrowLeft") go(Math.max(first, at - 1));
      else if (event.key === "ArrowRight") go(Math.min(last, at + 1));
      else if (event.key === "Home") go(first);
      else if (event.key === "End") go(last);
      else if (event.key === " " && !target?.closest("button, a")) play(!playing);
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
}

export function Steps({ walk, moments, trade }: { walk: Walk; moments: Moments; trade: Trade }) {
  const { at, last, go } = walk;
  const { before, buy, sell, buyOrder } = moments;
  const passed = buyOrder?.conditions.filter((condition) => condition.passed).length ?? 0;
  const end = sell ?? last;
  const steps = [
    ...(before === null ? [] : [{
      at: before, known: "매수 직전", ahead: `${momentLabel(buyOrder!.ordered_t)} 매수 직전`,
      told: buyOrder!.conditions.length ? `조건 ${buyOrder!.conditions.length}개 가운데 ${passed}개가 켜졌어요` : "사기로 한 봉이에요", ask: "무엇이 맞아서 샀는지",
    }]),
    { at: buy, known: "매수", ahead: `${momentLabel(trade.buy_t)} 매수`, told: `${number(buyOrder?.shares ?? trade.shares)}주를 ${won(buyOrder?.price ?? trade.buy_price)}에 샀어요`, ask: "얼마에 샀는지" },
    sell === null
      ? { at: end, known: "기간의 끝", ahead: "기간의 끝", told: `팔지 않았어요. 마지막 종가로 ${percent(trade.pnl_pct)}`, ask: "어떻게 끝났는지" }
      : { at: end, known: "매도", ahead: `${momentLabel(trade.sell_t!)} 매도`, told: `${EXIT_LABEL[trade.exit]}, ${won(trade.sell_price)}에 팔았어요 ${percent(trade.pnl_pct)}`, ask: "어떻게 끝났는지" },
  ];
  // 사고판 봉이 같으면 뒤의 것이 지금이다.
  const now = steps.findLastIndex((step) => step.at === at);
  return (
    <ol className="card debug-steps" aria-label="거래의 순간">
      {steps.map((step, index) => {
        const seen = at >= step.at; // 아직 오지 않은 일의 결과는 말하지 않는다(FE-DBG-06)
        return (
          <li key={index}>
            <button type="button" className={classes(index === now && "active", seen && "seen")} aria-current={index === now ? "step" : undefined} onClick={() => go(step.at)}>
              <i>{index + 1}</i>
              <span><strong>{seen ? step.known : step.ahead}</strong><small>{seen ? step.told : step.ask}</small></span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
