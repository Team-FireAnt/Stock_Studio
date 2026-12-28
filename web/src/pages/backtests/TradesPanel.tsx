import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import type { Backtest, BacktestResult, Trade } from '../../api/types';
import { EXIT } from '../../parts/trades';
import { TradeTable } from '../../parts/TradeTable';
import { Button, Empty, Panel, Segmented, Select } from '../../ui';
import { EVERY_TRADE, isLost, isWon, pickTrades, stocksIn } from './filter';
import { TradeChart } from './TradeChart';
import s from './TradesPanel.module.css';

export interface TradesPanelProps {
  backtest: Backtest;
  result: BacktestResult;
  selected: Trade;
  onSelect: (trade: Trade) => void;
}

/** 목록 위에 붙어 있는 머리 줄의 높이(px) */
const HEAD = 37;

/** 거래 목록과, 거기서 고른 거래의 차트. 종목을 고르면 그 종목의 차트와 거래만 본다. 목록은 안에서 스크롤되어 차트가 늘 함께 보인다 */
export function TradesPanel({ backtest, result, selected, onSelect }: TradesPanelProps) {
  const { trades } = result;
  const navigate = useNavigate();
  const [filter, setFilter] = useState(EVERY_TRADE);
  const shown = useMemo(() => pickTrades(trades, filter), [trades, filter]);
  // 자산 곡선에서 다른 종목의 거래를 고르면 볼 종목도 그 종목으로 바꾼다
  if (filter.symbol && filter.symbol !== selected.symbol) setFilter({ ...EVERY_TRADE, symbol: selected.symbol });
  const stocks = useMemo(() => stocksIn(trades), [trades]);
  /** 고른 종목의 거래. 차트의 앞뒤 버튼은 이 안에서 넘긴다 */
  const ofStock = useMemo(() => pickTrades(trades, { ...EVERY_TRADE, symbol: filter.symbol }), [trades, filter.symbol]);
  const exits = [...new Set(ofStock.map((t) => t.exit))];
  /** 다른 종목을 고르면 차트도 그 종목의 첫 거래로 옮긴다 */
  const pickStock = (symbol: string) => {
    setFilter({ ...EVERY_TRADE, symbol });
    const first = trades.find((t) => t.symbol === symbol);
    if (first && selected.symbol !== symbol) onSelect(first);
  };
  const debug = (trade: Trade) => navigate(`/backtests/${backtest.id}/debug/${trade.no}`);

  // 그래프의 표시나 앞뒤 버튼으로 고른 거래도 목록에서 보이게, 화면은 두고 목록만 스크롤한다
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = list.current!;
    const row = box.querySelector('tr[aria-current]')?.getBoundingClientRect();
    const { top, bottom } = box.getBoundingClientRect();
    if (!row) box.scrollTop = 0;
    else if (row.top < top + HEAD) box.scrollTop -= top + HEAD - row.top;
    else if (row.bottom > bottom) box.scrollTop += row.bottom - bottom;
  }, [selected.no, filter]);

  return (
    <Panel
      title="종목별 차트와 거래" sub="종목을 고르거나 줄을 누르면 차트가 그 종목의 그때로 옮겨 가요" flush
      actions={stocks.length > 1 && (
        <Select
          label="볼 종목" hideLabel size="s" value={filter.symbol} onChange={pickStock}
          options={[
            { value: '', label: `거래한 종목 모두 ${stocks.length}` },
            ...stocks.map(({ symbol, name, count }) => ({ value: symbol, label: `${name} ${count}번` })),
          ]}
        />
      )}
    >
      <TradeChart {...{ backtest, result, onSelect }} trade={selected} trades={ofStock} onDebug={debug} />
      <div className={s.filters}>
        <Segmented
          label="번 거래와 잃은 거래" size="s" value={filter.outcome}
          onChange={(outcome) => setFilter({ ...filter, outcome })}
          options={[
            { value: 'all', label: `전체 ${ofStock.length}` },
            { value: 'won', label: `번 거래 ${ofStock.filter(isWon).length}` },
            { value: 'lost', label: `잃은 거래 ${ofStock.filter(isLost).length}` },
          ]}
        />
        <Select
          label="판 방법" hideLabel size="s" value={filter.exit} onChange={(exit) => setFilter({ ...filter, exit })}
          options={[{ value: '', label: '판 방법 모두' }, ...exits.map((exit) => ({ value: exit, label: EXIT[exit] }))]}
        />
      </div>
      <div ref={list} className={s.list}>
        <TradeTable
          trades={shown} selected={selected.no} onSelect={onSelect} onDebug={debug}
          empty={
            <Empty
              title="고른 조건에 맞는 거래가 없어요"
              action={<Button size="s" onClick={() => setFilter({ ...EVERY_TRADE, symbol: filter.symbol })}>모두 보기</Button>}
            />
          }
        />
      </div>
    </Panel>
  );
}
