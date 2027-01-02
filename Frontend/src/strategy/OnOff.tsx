import { classes } from "@/components/ui";
import type { Strategy } from "@/lib/types";
import { turnOffChart, turnOffTrade, turnOnChart, useChartStrategies, useLive } from "./live";
import { useCheckState } from "./useCheck";

// 전략의 목록마다 나오는 것. 윗줄의 전략 등, 전략 화면, 내 투자가 함께 쓴다.

/** 전략의 종류나 틀린 곳의 수. */
export function StrategyAbout({ source }: { source: string }) {
  const { check, problem } = useCheckState(source);
  return (
    <small className={problem || check?.ok === false ? "up" : "muted"} title={problem ?? undefined}>
      {problem ? "검사하지 못했어요" : !check ? "검사하는 중" : !check.ok ? `틀린 곳 ${check.errors.length}개` : check.kind === "chart" ? "차트 전략" : "매매 전략"}
    </small>
  );
}

/** 켜짐·꺼짐 알약. 누르면 켜고 끈다. `before`는 켜기 전에 할 일이고, 저장한 전략을 준다. */
export function OnOff({ strategy, onRun, before }: { strategy: Strategy; onRun: (strategy: Strategy) => void; before?: () => Promise<Strategy | null> }) {
  const { check, problem } = useCheckState(strategy.source);
  const charts = useChartStrategies();
  const { on } = useLive();
  const drawing = charts.some((item) => item.id === strategy.id);
  const trading = on?.request.strategy_id === strategy.id;
  const isOn = drawing || trading;
  const toggle = async () => {
    // 켠 뒤에 코드의 종류를 바꾸거나 틀리게 고쳤어도 끌 수 있게, 켜져 있는지를 먼저 본다.
    if (drawing) return turnOffChart(strategy.id);
    if (trading && on) return void turnOffTrade(on);
    const saved = before ? await before() : strategy;
    if (!saved || !check?.ok) return;
    if (check.kind === "chart") turnOnChart(saved);
    else onRun(saved);
  };
  const about = isOn ? "눌러서 꺼요" : problem ?? (check?.ok === false ? "코드의 틀린 곳을 고치면 켤 수 있어요" : "눌러서 켜요");
  return (
    <button type="button" className="onoff" aria-pressed={isOn} aria-label={`${strategy.name} ${isOn ? "끄기" : "켜기"}`} disabled={!isOn && !check?.ok} title={about} onClick={() => void toggle()}>
      <span className={classes("lamp", isOn ? "on" : "off")} /> {isOn ? "켜짐" : "꺼짐"}
    </button>
  );
}
