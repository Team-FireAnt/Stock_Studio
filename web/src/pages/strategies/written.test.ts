import { expect, it } from 'vitest';
import { writtenIn } from './written';

const CHART = String.raw`// 15만 원에 사 둔 것
strategy "내 매매"   // 이름은 제목으로 바뀐다

target = stock("한미반도체")   // ----
fn 차이(내매수가, b) = (내매수가 - b) / b

on bar_close(1m) {
    // buy(target, 10shares)
    entry = crosses_above(target.close, highest(target.high[1], 20))
    signal 살때 = entry and between_time("09:05", "14:50") and market.name == "KOSPI"
    mark(entry, text="10주 매수! 손절 1.5%")
    plot(
        sma(target.close, 20),
        name="내 \"손절선\" // 1.5%",
        color=red
    )
    alert(살때, "사세요 10주")
    highlight(살때, name="사세요 10주")
    highlight(차이(target.close, sma(target.close, 5)) >= 1%, color=yellow)
}
`;

it('남이 읽게 되는 글과 이름을 모은다. 종목과 시각, 제목으로 바뀔 전략 이름은 뺀다', () => {
  expect(writtenIn(CHART)).toEqual({
    texts: ['15만 원에 사 둔 것', '이름은 제목으로 바뀐다', 'buy(target, 10shares)', '10주 매수! 손절 1.5%', '내 "손절선" // 1.5%', '사세요 10주'],
    names: ['target', '차이', '내매수가', 'entry', '살때'],
  });
});

it('사람이 지은 것이 없으면 비어 있다', () => {
  expect(writtenIn('strategy "빈 차트"\n\non bar_close(1m) {\n    plot(sma(close, 20))\n}\n')).toEqual({ texts: [], names: [] });
});
