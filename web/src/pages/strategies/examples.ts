import type { StrategyExample } from '../../api/types';
import { shared } from '../../state/shared';

/** 새 전략을 시작할 때 고르는 예제. 처음 쓰는 사람에게 권하는 것이 먼저 온다 */
export const examples = shared<StrategyExample[]>('/strategies/examples');

/** 종목 화면에서 넘어왔을 때의 첫 코드. 사고파는 규칙은 사용자가 정하도록 평균선만 그려 둔다 */
export const starter = (stock: string) => `// ${stock}의 차트에 20봉 평균을 그린다
on candle(1m) {
    plot(sma(close, 20), "주황")
}
`;

/** 첫 코드 그대로인지 */
export const isStarter = (source: string, stock: string) => source === starter(stock);
