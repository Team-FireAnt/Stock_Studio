import { useEffect, useState } from 'react';
import { fetchCandles } from '../../api/candles';
import { FIRST_DAY } from './settings';

/** 거래일을 알아보려고 일봉을 읽는 종목(삼성전자)과, 읽는 날의 수 */
const REFERENCE = '005930';
const COUNT = 400;

/** 백테스트를 돌릴 수 있는 날을 오래된 것부터. 서버가 따로 알려 주지 않아서 일봉이 있는 날 가운데 분봉이 저장된 날로 안다. 아직 모르면 undefined */
export function useDays(): readonly string[] | undefined {
  const [days, setDays] = useState<readonly string[]>();
  useEffect(() => {
    const control = new AbortController();
    fetchCandles({ code: REFERENCE, interval: '1d', count: COUNT }, control.signal)
      .then(({ candles }) => setDays(candles.map((c) => c.time.slice(0, 10)).filter((day) => day >= FIRST_DAY)))
      .catch(() => !control.signal.aborted && setDays([]));
    return () => control.abort();
  }, []);
  return days;
}
