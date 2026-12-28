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
    expect(marks('strategy "따라 사기" // 이름')).toEqual(['strategy:keyword', '"따라 사기":string', '// 이름:comment']);
    expect(marks('leader = stock("SK하이닉스")')).toEqual(['leader:defined', 'stock:call', '"SK하이닉스":string']);
    expect(marks('guard daily_loss_limit = 30000KRW')).toEqual([
      'guard:keyword', 'daily_loss_limit:param', '30000:number', 'KRW:unit',
    ]);
    expect(marks('on bar_close(1m) {')).toEqual(['on:keyword', 'bar_close:call', '1:number', 'm:unit']);
    expect(marks('trigger = leader.volume > sma(leader.volume[1], 20) * 3')).toEqual([
      'trigger:defined', 'volume:field', 'sma:call', 'volume:field', '1:number', '20:number', '3:number',
    ]);
    expect(marks('if entry and not holding(target) { buy(target, 10shares, max_slip=0.5%) }')).toEqual([
      'if:keyword', 'and:keyword', 'not:keyword', 'holding:call', 'buy:action', '10:number', 'shares:unit',
      'max_slip:param', '0.5:number', '%:unit',
    ]);
    expect(marks('signal breakout = close > top')).toEqual(['signal:keyword', 'breakout:defined', 'close:field']);
  });

  it('인자 이름이 뜻을 정하는 값을 구별한다', () => {
    expect(marks('highlight(trigger, color=yellow)')).toEqual(['highlight:action', 'color:param', 'yellow:atom']);
    // alert 는 부르면 문장이고, if_unfilled 뒤에서는 값이다
    expect(marks('stop_loss(target, 1.5%, if_unfilled=alert)').slice(-2)).toEqual(['if_unfilled:param', 'alert:atom']);
    expect(marks('alert(trigger, "급등")')[0]).toBe('alert:action');
    expect(marks('top(picks, 2, by=volume)')).toEqual(['top:call', '2:number', 'by:param', 'volume:field']);
  });

  it('새 낱말을 변수 이름으로 쓴 v0 코드는 변수로 본다', () => {
    const v0 = `on bar_close(1m) {
    if = close
    top = high
    where = if > top
    signal guard = where
    strategy = guard and close > where
}`;
    for (const word of ['if', 'top', 'where', 'guard', 'strategy']) expect(kindOf(v0, word), word).toEqual(['defined']);
    // 언어가 아는 이름도 이 코드가 만들었으면 변수다
    expect(kindOf('vwap = traded_value / volume\nsignal up = close > vwap', 'vwap')).toEqual(['defined']);
  });

  it('where 는 값 뒤와 이어지는 줄의 첫머리에서만 문법이다', () => {
    expect(kindOf('picks = targets where volume > 0shares', 'where')).toEqual(['keyword']);
    expect(kindOf('picks = theme("HBM").members\n        where volume > 0shares', 'where')).toEqual(['keyword']);
    expect(kindOf('x = [a, b] where close > open', 'where')).toEqual(['keyword']);
    expect(kindOf('x = close > where', 'where')).toEqual([]);
  });

  it('문장은 줄이 바뀔 때와 { 뒤에서 시작하고, 괄호 안의 줄바꿈으로는 끝나지 않는다', () => {
    expect(marks('on bar_close(1m) { signal up = close > open }')).toContain('signal:keyword');
    expect(kindOf('if a { if = 1', 'if')).toEqual(['keyword', 'defined']);
    // 여러 줄에 나눈 인자. color 는 변수를 만드는 것이 아니다
    expect(kindOf('mark(\n    trigger,\n    color=red\n)', 'color')).toEqual(['param']);
    // 괄호를 쓰다 만 줄이 있어도 } 뒤부터는 제 색으로 돌아온다
    expect(kindOf('if a {\n    buy(target, 10shares\n}\ntotal = 1', 'total')).toEqual(['defined']);
  });

  it('숫자와 단위를 나누고, 잘못 쓴 숫자는 한 덩어리로 표시한다', () => {
    expect(marks('x = -3% + 1000KRW')).toEqual(['x:defined', '3:number', '%:unit', '1000:number', 'KRW:unit']);
    for (const bad of ['10주', '3만원', '3krw', '10mfoo', '005930', '1_000', '1e3', '1.', '3%%'])
      expect(marks(`x = ${bad}`), bad).toEqual(['x:defined', `${bad}:invalid`]);
    // 띄어 쓴 % 는 단위가 아니다
    expect(marks('x = 3 %')).toEqual(['x:defined', '3:number']);
    expect(marks('close[1].x')).toEqual(['close:field', '1:number', 'x:field']);
  });

  it('글자 안의 // 와 따옴표에 속지 않는다', () => {
    expect(marks(String.raw`alert(up, "\"http://x\" 확인") // "끝`)).toEqual([
      'alert:action', String.raw`"\"http://x\" 확인":string`, '// "끝:comment',
    ]);
    expect(marks('x = "안 닫음\ny = 1')).toEqual(['x:defined', '"안 닫음:string', 'y:defined', '1:number']);
  });

  it('한글 이름과 예약어로 시작하는 이름도 이름 하나로 읽는다', () => {
    expect(marks('최고가 = highest(high[1], 20)')[0]).toBe('최고가:defined');
    expect(marks('signal_price = close')).toEqual(['signal_price:defined', 'close:field']);
    expect(marks('fn gap(a, b) = (a - b) / b')).toEqual(['fn:keyword', 'gap:defined']);
  });
});
