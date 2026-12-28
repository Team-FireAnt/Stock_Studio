/**
 * 봉 차트. 라이브러리 없이 캔버스에 직접 그린다.
 *
 *   const candles = useCandles(symbol, tf);
 *   const [studies, setStudies] = useStudies('stock');
 *   <StudyMenu studies={studies} onChange={setStudies} />
 *   <Chart
 *     symbol={symbol} name={name} tf={tf} studies={studies} tools
 *     bars={candles.bars} prevClose={candles.prevClose} live={candles.live} onNeedOlder={candles.loadOlder}
 *     loading={candles.loading} error={candles.error} onRetry={candles.reload}
 *   />
 *
 * bars, studies, drawings, orders, compare 는 내용이 바뀔 때만 새 배열이나 객체로 준다(useMemo).
 * 새것이 오면 지표를 다시 계산하고 다시 그린다.
 */
export { Chart, type ChartProps } from './Chart';
export { useCandles, type CandlesState } from './useCandles';
export { StudyMenu } from './StudyMenu';
export { useStudies } from './useStudies';
export { cssColor, defaultStudies, isHex, newStudy, STUDIES, studyLabel, type Color, type ColorName, type Study, type StudyKind } from './studies';
export { kindFor, type ChartKind } from './frame';
export type { Compare } from './model';
export { mergeBar } from './bars';
export { tickSize, toTick } from './scale';
export { frameName, isMinutes, MINUTES, spansDays, TF_LABEL } from './time';
