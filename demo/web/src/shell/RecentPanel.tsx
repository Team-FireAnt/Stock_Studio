import { useEffect } from 'react';
import { removeRecentStock, useRecentStocks } from '../state/recent';
import { openSearch } from '../state/search';
import { useStock } from '../state/stock';
import { Button, Empty, WatchButton } from '../ui';
import { DockBones, DockPanel, DockRow, type DockPanelProps } from './DockParts';

/** 최근에 연 종목. 이 브라우저에만 남는다 */
export function RecentPanel({ close }: DockPanelProps) {
  const symbols = useRecentStocks();
  return (
    <DockPanel title="최근 본 종목" close={close}>
      {symbols.length === 0 ? (
        <Empty
          icon="clock" title="아직 본 종목이 없어요" text="종목 화면을 열면 여기에 남아요."
          action={
            <Button size="s" onClick={openSearch}>
              종목 찾기
            </Button>
          }
        />
      ) : (
        <ul>
          {symbols.map((symbol) => (
            <Row key={symbol} symbol={symbol} />
          ))}
        </ul>
      )}
    </DockPanel>
  );
}

function Row({ symbol }: { symbol: string }) {
  const { data, error } = useStock(symbol);
  const unknown = error?.status === 404;
  useEffect(() => {
    if (unknown) removeRecentStock(symbol); // 주소를 잘못 쳐서 들어간 종목
  }, [unknown, symbol]);

  if (data)
    return (
      <DockRow stock={data} amount={data.price} pct={data.change_pct} action={<WatchButton stock={data} />} />
    );
  if (error) return <DockRow stock={{ symbol, name: symbol }} amount={null} pct={null} />;
  return (
    <li>
      <DockBones rows={1} />
    </li>
  );
}
