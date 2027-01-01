import { useEffect, useMemo, useState } from "react";
import { Link } from "@/components/link";
import { IndicatorButton, IntervalPicker, OverlayEditor } from "@/chart/ChartToolbar";
import { MarketChart } from "@/chart/MarketChart";
import { chartSettings, patchChart, type ChartSettings } from "@/chart/settings";
import { useChartLayer } from "@/chart/useLayer";
import { Icon } from "@/components/Icon";
import { classes, Dialog, Empty, PopoverButton, useSize } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { number, percent, toneOf } from "@/lib/format";
import { intervalLabel, LONG_INTERVALS, MINUTE_INTERVALS } from "@/lib/intervals";
import { recentStocks } from "@/lib/settings";
import { useLiveStock } from "@/lib/stocks";
import { useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { ChartInterval, Graph, RankingAnswer, Strategy } from "@/lib/types";
import { useWatchlist } from "@/lib/watchlist";
import { codeOf, companyId, supplyPartners } from "@/graph/model";
import { pickStock } from "@/shell/StockSearch";
import { turnOffChart, turnOnChart, useChartStrategy, useStrategies } from "@/strategy/live";
import { useCheckState } from "@/strategy/useCheck";
import { areasOf, boardStore, CELL_LIMIT, cellsOf, commonInterval, divide, fillCells, loadBoard, NAME_LIMIT, patchCell, removeCell, saveBoard, savedBoards, setIntervals, SPLITS, type Area, type Cell } from "./board";
import "./charts.css";

export default function ChartsPage() {
  const board = useStore(boardStore);
  const shown = cellsOf(board);
  const { areas, rows } = areasOf(board.split);
  useFirstStocks(shown);
  return (
    <div className="charts-page" style={{ minHeight: rows * 210 + 60 }}>
      <Toolbar />
      <div className="chart-cells" style={{ gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))` }}>
        {shown.map((cell, index) => (
          cell.code
            ? <ChartCell key={cell.id} cell={cell} code={cell.code} area={areas[index]} group={board.sync ? `charts:${cell.interval}` : null} alone={shown.length === 1} />
            : <EmptyCell key={cell.id} cell={cell} area={areas[index]} taken={shown.flatMap((item) => item.code ?? [])} />
        ))}
      </div>
    </div>
  );
}

const place = (area: Area) => ({ gridColumn: area.column, gridRow: area.row });

/** 처음 열었을 때는 최근 본 종목이나 거래대금 상위 종목으로 칸을 채워 둔다. */
function useFirstStocks(shown: Cell[]) {
  const untouched = shown.every((cell) => cell.code === null);
  useEffect(() => {
    if (!untouched) return;
    let alive = true;
    const seen = recentStocks.get().slice(0, 2);
    const wanted = seen.length === 2 ? Promise.resolve(seen) : topStocks("value").then((top) => [...new Set([...seen, ...top])].slice(0, 2));
    wanted.then((codes) => alive && boardStore.set((now) => (cellsOf(now).every((cell) => cell.code === null) ? fillCells(now, codes) : now)), () => {});
    return () => {
      alive = false;
    };
  }, [untouched]);
}

const topStocks = async (by: "value" | "rise"): Promise<string[]> => (await api.get<RankingAnswer>("/api/ranking", { by, limit: CELL_LIMIT })).rows.map((row) => row.code);

// ------------------------------------------------------------------ 도구 줄

function Toolbar() {
  const board = useStore(boardStore);
  const settings = useStore(chartSettings);
  const chart = useChartStrategy();
  return (
    <div className="card charts-toolbar">
      <div className="segmented split-picker" role="group" aria-label="칸 나누기">
        {SPLITS.map((split) => (
          <button key={split.id} type="button" aria-pressed={board.split === split.id} aria-label={split.label} title={split.label} onClick={() => boardStore.set((now) => divide(now, split.id))}><SplitIcon id={split.id} /></button>
        ))}
      </div>
      <IntervalPicker value={commonInterval(cellsOf(board))} onChange={(interval) => boardStore.set((now) => setIntervals(now, interval))} />
      <button type="button" className="charts-button" aria-pressed={board.sync} title="봉 길이가 같은 칸끼리 보는 구간과 십자선을 맞춰요" onClick={() => boardStore.set((now) => ({ ...now, sync: !now.sync }))}><Icon name="crosshair" size={18} /> 함께 움직이기</button>
      <IndicatorButton buttonClass="charts-button" value={settings.indicators} onChange={(indicators) => patchChart({ indicators })} label={<><Icon name="chart" size={18} /> 지표</>} />
      <PopoverButton label="차트에 겹쳐 그릴 전략 고르기" buttonClass="charts-button" className="menu" width={300} button={<><Icon name="code" size={18} /> <span className="ellipsis">{chart ? chart.name : "코드 겹쳐 그리기"}</span></>}>
        {(close) => <StrategyLayers close={close} />}
      </PopoverButton>
      <span className="grow" />
      <PopoverButton label="칸 채우기" buttonClass="charts-button" align="right" className="menu" button="칸 채우기">{(close) => <FillMenu close={close} />}</PopoverButton>
      <PopoverButton label="배치 저장하고 불러오기" buttonClass="charts-button" align="right" width={320} button="배치 저장">{(close) => <SavedMenu close={close} />}</PopoverButton>
    </div>
  );
}

function SplitIcon({ id }: { id: string }) {
  const { areas, rows } = areasOf(id);
  const [width, height] = [18, 14];
  return (
    <svg width="22" height="18" viewBox="-2 -2 22 18" aria-hidden="true">
      {areas.map((area, index) => {
        const [left, across] = area.column.split(" / span ").map(Number);
        const [top, down = 1] = area.row.split(" / span ").map(Number);
        return <rect key={index} x={((left - 1) / 6) * width + 0.7} y={((top - 1) / rows) * height + 0.7} width={(across / 6) * width - 1.4} height={(down / rows) * height - 1.4} rx="1.4" fill="none" stroke="currentColor" strokeWidth="1.5" />;
      })}
    </svg>
  );
}

/** 켜 둔 차트 전략을 칸마다 그린다(FE-MULTI-05). 하나만 켤 수 있어서 고르면 바꿔 켠다. */
function StrategyLayers({ close }: { close: () => void }) {
  const { strategies, query } = useStrategies();
  const on = useChartStrategy();
  return (
    <>
      <button type="button" className="menu-item" aria-pressed={!on} onClick={() => { turnOffChart(); close(); }}><span className="grow">겹치지 않기</span>{!on && <Icon name="check" size={16} />}</button>
      <hr />
      {strategies.map((strategy) => <LayerItem key={strategy.id} strategy={strategy} on={on?.id === strategy.id} close={close} />)}
      {query.data && strategies.length === 0 && <p className="menu-note">아직 전략이 없어요.</p>}
      <p className="menu-note">차트 전략만 그려요. 매매 전략은 서버에서 돌아서 차트에 그리지 않아요. <Link to="/strategies/new" className="link" onClick={close}>전략 만들기</Link></p>
    </>
  );
}

function LayerItem({ strategy, on, close }: { strategy: Strategy; on: boolean; close: () => void }) {
  const { check, problem } = useCheckState(strategy.source);
  const chart = check?.ok === true && check.kind === "chart";
  const about = problem ? "검사하지 못했어요" : !check ? "검사하는 중" : !check.ok ? "틀린 곳이 있어요" : chart ? "차트만 그려요" : "매매 전략";
  const pick = () => {
    if (!on) turnOnChart(strategy); // 다른 것이 켜져 있으면 바꾸지 않고 까닭을 알린다(FE-STRAT-11)
    close();
  };
  return <button type="button" className="menu-item" aria-pressed={on} disabled={!chart} onClick={pick}><span className="grow ellipsis">{strategy.name}</span>{on ? <Icon name="check" size={16} /> : <small className="muted">{about}</small>}</button>;
}

function FillMenu({ close }: { close: () => void }) {
  const { codes: watched } = useWatchlist();
  const fill = async (read: () => Promise<string[]>, nothing: string) => {
    close();
    try {
      const codes = await read();
      if (codes.length === 0) showToast(nothing, "warn");
      else boardStore.set((now) => fillCells(now, codes));
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  };
  const relations = async () => {
    close();
    const stock = await pickStock({ title: "어느 회사의 납품 관계를 볼까요?", action: "채우기" });
    if (!stock) return;
    await fill(async () => {
      const graph = await api.get<Graph>("/api/graph", { id: companyId(stock.code), kind: "supply", limit: CELL_LIMIT });
      const partners = supplyPartners(graph).map((partner) => codeOf(partner.id)).filter((code) => code !== null); // 해외나 비상장 회사는 차트가 없다
      return partners.length === 0 ? [] : [stock.code, ...partners];
    }, `${stock.name}의 납품 관계가 아직 등록되지 않았어요.`);
  };
  return (
    <>
      <button type="button" className="menu-item" onClick={() => void fill(() => topStocks("value"), "아직 오늘 거래된 종목이 없어요.")}>거래대금 상위 {CELL_LIMIT}종목</button>
      <button type="button" className="menu-item" onClick={() => void fill(() => topStocks("rise"), "아직 오늘 오른 종목이 없어요.")}>오른 상위 {CELL_LIMIT}종목</button>
      <button type="button" className="menu-item" onClick={() => void fill(async () => watched, "관심 종목이 없어요. 오른쪽 옆 칸에서 담을 수 있어요.")}>관심 종목</button>
      <button type="button" className="menu-item" onClick={() => void relations()}>한 회사의 납품 관계</button>
    </>
  );
}

function SavedMenu({ close }: { close: () => void }) {
  const saved = useStore(savedBoards);
  const [name, setName] = useState("");
  const exists = saved.some((item) => item.name === name.trim());
  const save = () => {
    if (!name.trim()) return;
    savedBoards.set((now) => saveBoard(now, name, boardStore.get()));
    showToast(`"${name.trim()}" 배치를 저장했어요.`, "good");
    close();
  };
  return (
    <div className="saved-boards">
      <form className="row" onSubmit={(event) => { event.preventDefault(); save(); }}>
        <input className="input grow" value={name} maxLength={NAME_LIMIT} placeholder={`이름 (${NAME_LIMIT}자까지)`} aria-label="배치의 이름" data-autofocus="" onChange={(event) => setName(event.target.value)} />
        <button type="submit" className="button primary" disabled={!name.trim()}>{exists ? "덮어쓰기" : "저장"}</button>
      </form>
      {saved.length === 0 ? <p className="muted small-text">지금의 칸, 종목, 봉 길이를 이름을 붙여 저장해 둘 수 있어요.</p> : (
        <ul>
          {saved.map((item) => (
            <li key={item.name}>
              <button type="button" className="menu-item grow" onClick={() => { boardStore.set((now) => loadBoard(now, item)); close(); }}><SplitIcon id={item.split} /><span className="grow ellipsis">{item.name}</span></button>
              <button type="button" className="icon-button" aria-label={`${item.name} 배치 지우기`} title="지우기" onClick={() => savedBoards.set((now) => now.filter((other) => other.name !== item.name))}><Icon name="trash" size={16} /></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 칸

const change = (cell: Cell, patch: Partial<Cell>) => boardStore.set((now) => patchCell(now, cell.id, patch));
const askStock = async (cell: Cell, taken: string[] = []) => {
  const stock = await pickStock({ title: "이 칸에 띄울 종목 고르기", action: "띄우기", exclude: taken });
  if (stock) change(cell, { code: stock.code });
};

function EmptyCell({ cell, area, taken }: { cell: Cell; area: Area; taken: string[] }) {
  return (
    <section className="card chart-cell" style={place(area)} aria-label="빈 칸">
      <Empty title="빈 칸이에요" icon="candle" action={<button type="button" className="button small" onClick={() => void askStock(cell, taken)}>종목 고르기</button>} />
    </section>
  );
}

const PRICE_KINDS = ["sma", "ema", "bollinger", "vwap"];

function ChartCell({ cell, code, area, group, alone }: { cell: Cell; code: string; area: Area; group: string | null; alone: boolean }) {
  const [box, size] = useSize<HTMLDivElement>();
  const stock = useLiveStock(code);
  const layer = useChartLayer(code);
  const settings = useStore(chartSettings);
  const [overlaying, setOverlaying] = useState(false);
  // 작은 칸에는 글자를 줄이고, 더 작으면 아래쪽 칸을 접는다(FE-MULTI-06).
  const compact = size.width < 520 || size.height < 300;
  const tiny = size.width < 300 || size.height < 200;
  const shown = useMemo<ChartSettings>(() => (tiny ? { ...settings, legend: false, compare: null, indicators: settings.indicators.filter((item) => PRICE_KINDS.includes(item.kind)) } : settings), [settings, tiny]);
  const name = stock?.name ?? code;
  return (
    <section className="card chart-cell" style={place(area)} aria-label={`${name} ${intervalLabel(cell.interval)}`}>
      <header>
        <button type="button" className="cell-name" title="다른 종목으로 바꾸기" onClick={() => void askStock(cell)}>{name}</button>
        <span className={classes("cell-price", toneOf(stock?.change_pct))}><b>{number(stock?.price)}</b> <b>{percent(stock?.change_pct)}</b></span>
        <span className="grow" />
        <PopoverButton label={`봉 길이 ${intervalLabel(cell.interval)}`} title="이 칸의 봉 길이" align="right" buttonClass="text-button cell-interval" className="menu cell-intervals" button={intervalLabel(cell.interval)}>
          {(close) => [...MINUTE_INTERVALS, ...LONG_INTERVALS, "tick" as ChartInterval].map((interval) => (
            <button key={interval} type="button" className={classes("menu-item", interval === cell.interval && "active")} onClick={() => { change(cell, { interval }); close(); }}>{intervalLabel(interval)}</button>
          ))}
        </PopoverButton>
        <PopoverButton label={`${name} 칸의 할 일`} align="right" buttonClass="icon-button" className="menu" button={<Icon name="more" size={18} />}>
          {(close) => (
            <>
              <button type="button" className="menu-item" onClick={() => { close(); void askStock(cell); }}>종목 바꾸기</button>
              <button type="button" className="menu-item" onClick={() => { close(); setOverlaying(true); }}>다른 종목 겹쳐 그리기</button>
              <Link className="menu-item" to={`/stock/${code}`}>종목 화면으로 가기</Link>
              {!alone && <button type="button" className="menu-item" onClick={() => { close(); boardStore.set((now) => removeCell(now, cell.id)); }}>이 칸 빼기</button>}
            </>
          )}
        </PopoverButton>
      </header>
      <div ref={box} className="cell-body">
        {size.width > 0 && <MarketChart code={code} interval={cell.interval} settings={shown} strategy={layer} group={group} compact={compact} untitled initialCount={Math.max(40, Math.round(size.width / 5))} className={tiny ? "tiny" : undefined} />}
      </div>
      {overlaying && <Dialog title={`${name}에 겹쳐 그리기`} width={420} onClose={() => setOverlaying(false)}><OverlayEditor code={code} /></Dialog>}
    </section>
  );
}
