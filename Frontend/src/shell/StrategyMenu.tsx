import { useState } from "react";
import { useNavigate } from "react-router";
import { Link } from "@/components/link";
import { Icon } from "@/components/Icon";
import { classes, PopoverButton, Problem } from "@/components/ui";
import { momentLabel, timeLabel } from "@/lib/clock";
import { plainPercent, withUnit } from "@/lib/format";
import { nameOf, useStocks } from "@/lib/stocks";
import type { LiveStrategy, Strategy } from "@/lib/types";
import { useLoginPath, useUser } from "@/lib/user";
import { AccountBadge } from "@/strategy/account";
import { useChartStrategies, useLive, useStrategies } from "@/strategy/live";
import { OnOff, StrategyAbout } from "@/strategy/OnOff";
import { RunDialog } from "@/strategy/RunDialog";
import { SilentNotice } from "@/strategy/SilentNotice";

/** 윗줄의 전략 등(FE-SHELL-04). 펼치면 전략마다 켜고 끄고, 켜 둔 매매 전략의 상태를 본다. */
export function StrategyMenu({ compact }: { compact: boolean }) {
  const charts = useChartStrategies();
  const { on } = useLive();
  const [running, setRunning] = useState<Strategy | null>(null);
  const count = charts.length + (on ? 1 : 0);
  const stuck = on?.no_data_since != null || on?.state === "error";
  const label = count > 0 ? `전략 ${count}개 켜짐` : "전략 꺼짐";
  return (
    <>
      <PopoverButton
        label={`${label}. 펼쳐서 켜고 꺼요`} align="right" width={380} buttonClass={classes("strategy-lamp", compact && "compact")} className="strategy-menu"
        button={<><span className={classes("lamp", stuck ? "warn" : count > 0 ? "on" : "off")} />{!compact && <span>{label}</span>}</>}
      >
        {(close) => <Menu close={close} onRun={setRunning} />}
      </PopoverButton>
      {running && <RunDialog strategy={running} onClose={() => setRunning(null)} />}
    </>
  );
}

function Menu({ close, onRun }: { close: () => void; onRun: (strategy: Strategy) => void }) {
  const user = useUser();
  const login = useLoginPath();
  const navigate = useNavigate();
  const { strategies, query } = useStrategies();
  const { on, ended } = useLive();
  if (!user) {
    return (
      <div className="empty">
        <strong>로그인하면 전략을 쓸 수 있어요</strong>
        <Link className="button primary small" to={login} onClick={close}>로그인</Link>
      </div>
    );
  }
  return (
    <>
      <div className="menu-head">
        <h2>내 전략</h2>
        <button type="button" className="button small" onClick={() => { close(); void navigate("/strategies/new"); }}><Icon name="plus" size={16} /> 새 전략</button>
      </div>
      {on && <LiveCard live={on} />}
      {!on && ended && ended.ended && <EndedCard live={ended} strategies={strategies} onRun={(strategy) => { close(); onRun(strategy); }} />}
      <ul className="strategy-list">
        {query.error !== null && strategies.length === 0 && <Problem error={query.error} onRetry={() => void query.reload()} />}
        {query.data && strategies.length === 0 && <li className="empty"><strong>아직 전략이 없어요</strong><span>빈 전략이나 예제에서 시작해 보세요.</span></li>}
        {strategies.map((strategy) => <StrategyRow key={strategy.id} strategy={strategy} close={close} onRun={onRun} />)}
      </ul>
      <p className="menu-note">차트 전략은 차트에 그리기만 하고, 매매 전략은 서버에서 돌아 주문을 내요. 차트 전략은 여러 개, 매매 전략은 하나를 켤 수 있어요.</p>
    </>
  );
}

function StrategyRow({ strategy, close, onRun }: { strategy: Strategy; close: () => void; onRun: (strategy: Strategy) => void }) {
  return (
    <li>
      <Link to={`/strategies/${strategy.id}`} className="grow" onClick={close}>
        <strong className="ellipsis">{strategy.name}</strong>
        <StrategyAbout source={strategy.source} />
      </Link>
      <OnOff strategy={strategy} onRun={(item) => { close(); onRun(item); }} />
    </li>
  );
}

/** 켜 둔 매매 전략의 이름, 켠 때, 마지막으로 판단한 봉, 설정, 신호등(FE-RUN-07, FE-RUN-08). */
function LiveCard({ live }: { live: LiveStrategy }) {
  useStocks(live.request.codes);
  return (
    <div className="live-card">
      <div className="row"><strong className="grow ellipsis">{live.name}</strong><AccountBadge /></div>
      <dl className="kv small">
        <dt>켠 때</dt><dd>{momentLabel(live.started_t)}</dd>
        <dt>마지막으로 판단한 봉</dt><dd>{live.judged_t ? `${timeLabel(live.judged_t)} 봉` : "아직 없어요"}</dd>
        <dt>종목</dt><dd className="ellipsis">{live.request.codes.map(nameOf).join(", ")}</dd>
        <dt>수수료 · 세금</dt><dd>{plainPercent(live.request.fee_pct, 3)} · {plainPercent(live.request.tax_pct, 2)}</dd>
      </dl>
      <SilentNotice live={live} />
      {live.request.codes.map((code) => {
        const conditions = live.conditions.filter((condition) => condition.code === code);
        if (conditions.length === 0) return null;
        return (
          <div key={code} className="live-conditions">
            <span className="muted">{nameOf(code)}</span>
            {conditions.map((condition, index) => (
              <span key={index} className="row" title={`왼쪽 ${withUnit(condition.left, condition.unit)}, 오른쪽 ${withUnit(condition.right, condition.unit)}`}>
                <span className={classes("lamp", condition.passed === true && "on")} />
                <span className="grow ellipsis">{condition.text}</span>
                <small className="muted">{condition.passed === null ? "값 없음" : condition.passed ? "맞음" : "아님"}</small>
              </span>
            ))}
          </div>
        );
      })}
      <Link to="/my/live" className="text-button">주문과 손익 보기</Link>
    </div>
  );
}

/** 서버가 멈춘 매매 전략의 까닭을 알리고 다시 켤 수 있게 한다(FE-RUN-10). 사람이 끈 것은 알리지 않는다. */
function EndedCard({ live, strategies, onRun }: { live: LiveStrategy; strategies: Strategy[]; onRun: (strategy: Strategy) => void }) {
  if (live.state !== "error") return null;
  const strategy = strategies.find((item) => item.id === live.request.strategy_id);
  return (
    <div className="live-card">
      <p className="notice bad"><span><strong>{live.name}</strong> 전략이 멈췄어요. {live.ended}</span></p>
      {strategy && <button type="button" className="button small" onClick={() => onRun(strategy)}>다시 켜기</button>}
    </div>
  );
}
