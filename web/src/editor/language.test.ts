import { highlightTree, tagHighlighter } from '@lezer/highlight';
import { describe, expect, it } from 'vitest';
import { alchemy, kinds } from './language';

const names = tagHighlighter(Object.entries(kinds).map(([name, tag]) => ({ tag, class: name })));

/** 색이 붙은 낱말만 "낱말:종류" 로 */
function marks(code: string): string[] {
  const out: string[] = [];
  highlightTree(alchemy.parser.parse(code), names, (from, to, kind) => out.push(`${code.slice(from, to)}:${kind}`));
  return out;
}
/** 코드에 나온 word 마다 붙은 종류 */
const kindOf = (code: string, word: string) =>
  marks(code).filter((m) => m.startsWith(`${word}:`)).map((m) => m.slice(word.length + 1));

describe('색 입히기', () => {
  it('전략 한 편의 낱말을 가려낸다', () => {
    expect(marks('guard { stop_loss = 3% } // 손절')).toEqual(['guard:keyword', 'stop_loss:param', '3:number', '%:unit', '// 손절:comment']);
    expect(marks('on candle(1m) {')).toEqual(['on:keyword', 'candle:call', '1:number', 'm:unit']);
    expect(marks('trigger = volume > sma(volume[1], 20) * 3')).toEqual([
      'trigger:defined', 'volume:field', 'sma:call', 'volume:field', '1:number', '20:number', '3:number',
    ]);
    expect(marks('if entry and not weak { buy(10주) }')).toEqual(['if:keyword', 'and:keyword', 'not:keyword', 'buy:action', '10:number', '주:unit']);
    expect(marks('signal breakout = close > peak[1]')).toEqual(['signal:keyword', 'breakout:defined', 'close:field', '1:number']);
    expect(marks('plot(fast, "빨강")')).toEqual(['plot:action', '"빨강":string']);
    expect(marks('panel("RSI") { hline(70, "빨강") }')).toEqual(['panel:action', '"RSI":string', 'hline:action', '70:number', '"빨강":string']);
  });

  it('점 뒤의 이름은 그것이 가진 값이다', () => {
    expect(marks('rise = leader.change_from_prev_close_pct')).toEqual(['rise:defined', 'leader:field', 'change_from_prev_close_pct:field']);
    expect(marks('half = position.shares / 2')).toEqual(['half:defined', 'position:field', 'shares:field', '2:number']);
    expect(marks('contains_stock(leader.suppliers, stock)')).toEqual(['contains_stock:call', 'leader:field', 'suppliers:field', 'stock:field']);
  });

  it('이 코드가 만든 이름은 언어의 이름과 같아도 변수로 본다', () => {
    const code = 'on candle(1m) {\n    volume = sma(close, 3)\n    plot(volume)\n}';
    expect(kindOf(code, 'volume')).toEqual(['defined']);
    expect(kindOf('x = true and false', 'true')).toEqual(['atom']);
  });

  it('문장은 줄이 바뀔 때와 { 뒤에서 시작하고, 괄호 안의 줄바꿈으로는 끝나지 않는다', () => {
    expect(kindOf('on candle(1m) { a = close }', 'a')).toEqual(['defined']);
    expect(kindOf('x = sma(\n  close,\n  3)', 'close')).toEqual(['field']);
    expect(kindOf('guard { stop_loss = 3% }\non candle(1m) {\n  stop = close\n}', 'stop')).toEqual(['defined']);
  });

  it('숫자와 단위를 나누고, 없는 단위는 따로 표시한다', () => {
    expect(marks('hline(80000원)')).toEqual(['hline:action', '80000:number', '원:unit']);
    expect(marks('x = traded_value >= 1억')).toEqual(['x:defined', 'traded_value:field', '1:number', '억:unit']);
    expect(marks('y = 100만원 + 1.5%')).toEqual(['y:defined', '100:number', '만원:unit', '1.5:number', '%:unit']);
    expect(marks('buy(10shares)')).toEqual(['buy:action', '10:number', 'shares:invalid']);
    expect(marks('z = 3KRW')).toEqual(['z:defined', '3:number', 'KRW:invalid']);
  });

  it('글자 안의 // 와 따옴표에 속지 않는다', () => {
    expect(marks('marker(x, "a // b", "노랑") // 끝')).toEqual(['marker:action', '"a // b":string', '"노랑":string', '// 끝:comment']);
    expect(marks('marker(x, "따\\"옴표")')).toEqual(['marker:action', '"따\\"옴표":string']);
  });

  it('한글 이름과 예약어로 시작하는 이름도 이름 하나로 읽는다', () => {
    expect(marks('평균 = sma(close, 3)')).toEqual(['평균:defined', 'sma:call', 'close:field', '3:number']);
    expect(marks('online = close')).toEqual(['online:defined', 'close:field']);
  });
});
