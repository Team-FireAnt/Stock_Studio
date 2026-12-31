import { useEffect } from 'react';
import { useChannels } from '../api/live';
import { pickStock } from '../state/search';
import { reloadWatchlist, setWatchQuote, toggleWatch, useWatchlist } from '../state/watchlist';
import { Button, Empty, IconButton, Loaded, WatchButton } from '../ui';
import { DockBones, DockPanel, DockRow, type DockPanelProps } from './DockParts';

/** 관심 종목. 열려 있는 동안만 종목마다 시세를 듣는다 */
export function WatchPanel({ close }: DockPanelProps) {
  const watchlist = useWatchlist();
  const list = watchlist.data ?? [];
  useChannels(list.map((q) => `quote:${q.symbol}` as const), (_, quote) => setWatchQuote(quote));

  // 닫혀 있는 동안에는 시세를 듣지 않았으므로, 열 때 한 번 새로 읽는다
  useEffect(() => void reloadWatchlist(), []);

  async function add() {
    const stock = await pickStock('관심 종목에 넣을 종목', { unquoted: true });
    if (stock && !list.some((q) => q.symbol === stock.symbol)) toggleWatch(stock);
  }

  const plus = <IconButton icon="plus" label="관심 종목 넣기" size="s" onClick={add} />;
  return (
    <DockPanel title="관심 종목" close={close} actions={plus}>
      <Loaded from={{ ...watchlist, reload: reloadWatchlist }} skeleton={<DockBones />}>
        {(quotes) =>
          quotes.length === 0 ? (
            <Empty
              icon="star" title="관심 종목이 없어요" text="자주 보는 종목을 넣어 두면 어느 화면에서나 볼 수 있어요."
              action={
                <Button size="s" onClick={add}>
                  종목 찾기
                </Button>
              }
            />
          ) : (
            <ul>
              {quotes.map((q) => (
                <DockRow
                  key={q.symbol} stock={q} amount={q.price} pct={q.change_pct} action={<WatchButton stock={q} />}
                />
              ))}
            </ul>
          )
        }
      </Loaded>
    </DockPanel>
  );
}
