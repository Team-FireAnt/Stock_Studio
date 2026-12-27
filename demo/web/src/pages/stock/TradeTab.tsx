import { flushSync } from 'react-dom';
import type { StockDetail } from '../../api/types';
import { Desk, Panel, Skeleton, useDesk } from '../../ui';
import { BookBones, BookPanel } from './BookPanel';
import { ChartPanel } from './ChartPanel';
import { CommunityPanel } from './CommunityPanel';
import { TRADE } from './desk';
import { NewsPanel } from './NewsPanel';
import { pickPrice, useDraft } from './order/draft';
import { OrderPanel } from './OrderPanel';
import { PricesPanel } from './PricesPanel';
import { StrengthPanel } from './StrengthPanel';
import styles from './TradeTab.module.css';
import { TradesPanel } from './TradesPanel';
import { useOrders } from './useOrders';

export interface TradeTabProps {
  stock: StockDetail;
  /** 주면 패널을 옮기고 더하고 빼는 중이다. 마치면 부른다 */
  onDone?: () => void;
}

/** 차트·주문 탭. 패널의 자리와 크기는 사용자가 정한다 */
export function TradeTab({ stock, onDone }: TradeTabProps) {
  const desk = useDesk(TRADE);
  const [draft, edit] = useDraft(stock);
  const orders = useOrders(stock.symbol);

  /** 호가에서 누른 가격을 주문 창에 넣는다 */
  function pick(price: number) {
    const byKey = document.activeElement?.matches(':focus-visible');
    let hidden: string | null = null;
    flushSync(() => {
      edit((was) => pickPrice(was, price));
      hidden = desk.show('order'); // 주문이 다른 탭 뒤에 있을 수 있다
    });
    // 그때 호가가 가려지면 키보드로 누른 가격이 사라지므로 이어서 수량을 칠 수 있게 한다
    if (hidden === 'book' && byKey) document.querySelector<HTMLInputElement>('input[name=quantity]')?.focus();
  }

  return (
    <Desk
      desk={desk} onDone={onDone} className={styles.desk}
      panels={{
        chart: <ChartPanel stock={stock} orders={orders.filled} />,
        book: <BookPanel stock={stock} onPick={desk.has('order') ? pick : undefined} />,
        order: (
          <OrderPanel stock={stock} draft={draft} onDraft={edit} orders={orders.all} onChanged={orders.reload} />
        ),
        trades: <TradesPanel stock={stock} />,
        talk: <CommunityPanel symbol={stock.symbol} />,
        news: <NewsPanel stock={stock} />,
        prices: <PricesPanel stock={stock} />,
        strength: <StrengthPanel stock={stock} />,
      }}
    />
  );
}

/** 종목을 읽는 동안. 이 사용자의 배치 그대로라서 읽은 뒤에도 상자가 움직이지 않는다 */
export const TradeBones = () => (
  <Desk
    desk={useDesk(TRADE)} still className={styles.desk}
    panels={{
      chart: <Panel flush aria-label="차트" />,
      book: <Panel flush title="호가"><BookBones /></Panel>,
      order: <Panel flush title="주문"><div className={styles.bones}><Skeleton height={377} /></div></Panel>,
      trades: <Panel flush aria-label="체결" />,
      talk: <Panel flush title="커뮤니티" />,
      news: <Panel flush title="뉴스·공시" />,
      prices: <Panel flush title="가격대별 거래량" />,
      strength: <Panel flush title="체결강도" />,
    }}
  />
);
