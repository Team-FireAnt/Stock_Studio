import type { StrategyExample } from '../../api/types';
import { shared } from '../../state/shared';

/** 새 전략을 시작할 때 고르는 예제. 처음 쓰는 사람에게 권하는 것이 먼저 온다 */
export const examples = shared<StrategyExample[]>('/strategies/examples');

/** 종목 화면에서 넘어왔을 때의 첫 코드. 사고파는 규칙은 사용자가 정하도록 평균선만 그려 둔다 */
export const starter = (stock: string) => `strategy "${stock} 전략"

target = stock("${stock}")

on bar_close(1m) {
    plot(sma(target.close, 20), name="20봉 평균", color=orange)
}
`;

/** 첫 코드 그대로인지. 이름에는 번호가 붙었을 수 있어서 첫 줄은 견주지 않는다 */
export const isStarter = (source: string, stock: string) => rest(source) === rest(starter(stock));
const rest = (source: string) => source.slice(source.indexOf('\n'));
