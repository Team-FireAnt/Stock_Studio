import { useEffect, useRef } from 'react';
import { forget } from '../../api/client';
import { useHas } from '../../state/status';
import { useStock } from '../../state/stock';

/** 실시간 채널에 없는 값(거래대금 순위, 평소와 견준 거래량, 정규장 밖의 가격, 테마)을 다시 읽는 간격(ms) */
const REFRESH = 15_000;

/** 종목 화면이 쓰는 종목 하나. 현재가는 체결마다, 나머지는 15초마다 새로워진다. 1분봉만 있으면 봉이 올 때 모두 함께 새로워진다 */
export function useDetail(symbol: string) {
  const stock = useStock(symbol);
  const { reload } = stock;
  useEffect(() => {
    const timer = setInterval(reload, REFRESH);
    return () => clearInterval(timer);
  }, [reload]);
  const volume = useHas('trades') ? undefined : stock.data?.volume;
  const seen = useRef(volume);
  useEffect(() => {
    if (seen.current !== undefined && volume !== seen.current) reload();
    seen.current = volume;
  }, [volume, reload]);
  // 떠날 때 읽은 값을 버린다. 남겨 두면 다시 왔을 때 지난 가격이 잠깐 보이고, 주문 창에는 그대로 들어간다
  useEffect(() => () => forget(`/stocks/${symbol}`), [symbol]);
  return stock;
}
