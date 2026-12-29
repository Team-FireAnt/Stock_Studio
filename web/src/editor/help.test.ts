import { CompletionContext } from '@codemirror/autocomplete';
import { EditorState } from '@codemirror/state';
import { describe, expect, it } from 'vitest';
import { complete, ownNames, wordAt } from './help';
import { alchemy } from './language';

import { WORDS } from './words';

/** 코드의 | 자리에 커서를 두고 자동완성을 부른다 */
function at(code: string, explicit = false) {
  const pos = code.indexOf('|');
  const state = EditorState.create({ doc: code.replace('|', ''), extensions: alchemy });
  const found = complete(WORDS)(new CompletionContext(state, pos, explicit));
  return found && { from: found.from, names: found.options.map((o) => o.label) };
}

describe('자동완성', () => {
  it('점 뒤에는 앞의 것이 가진 값만 나온다', () => {
    expect(at('x = position.|')!.names).toEqual(['shares', 'avg_entry_price', 'return_pct']);
    expect(at('x = leader.|')!.names).toEqual(['close', 'change_from_prev_close_pct', 'suppliers', 'customers', 'ticker']);
    expect(at('x = leader.cl|')).toMatchObject({ from: 11 });
    expect(at('x = 3.|')!.names).toEqual([]);
  });

  it('문장의 첫머리에만 오는 낱말은 다른 자리에 나오지 않는다', () => {
    const first = at('on candle(1m) {\n    |', true)!.names;
    for (const name of ['if', 'signal', 'buy', 'plot', 'close', 'sma']) expect(first).toContain(name);
    const inside = at('x = close > |', true)!.names;
    for (const name of ['close', 'sma', 'leader.close', 'and']) expect(inside).toContain(name);
    for (const name of ['if', 'guard', 'buy', 'plot']) expect(inside).not.toContain(name);
  });

  it('윗줄에서 만든 이름을 권하고, 신호의 이름은 차트 문장에서만 권한다', () => {
    const code = '평균 = sma(close, 3)\nsignal 돌파 = close > 평균\n';
    expect(at(`${code}x = |`, true)!.names).toContain('평균');
    expect(at(`${code}x = |`, true)!.names).not.toContain('돌파');
    expect(at(`${code}marker(|`, true)!.names).toContain('돌파');
  });

  it('글자, 주석, 숫자에서는 끼어들지 않는다', () => {
    expect(at('plot(x, "파|")')).toBeNull();
    expect(at('// clo|')).toBeNull();
    expect(at('x = 3|')).toBeNull();
    expect(at('x = |')).toBeNull(); // 아직 아무것도 치지 않았다
  });
});

describe('설명', () => {
  const state = (code: string) => EditorState.create({ doc: code, extensions: alchemy });
  const nameAt = (code: string, word: string, side: -1 | 1 = 1) =>
    wordAt(WORDS, state(code), code.indexOf(word), side)?.word.name ?? null;

  it('마우스 아래의 낱말을 찾는다', () => {
    expect(nameAt('x = sma(close, 3)', 'sma')).toBe('sma');
    expect(nameAt('x = sma(close, 3)', 'close')).toBe('close');
    expect(nameAt('x = position.shares', 'shares')).toBe('position.shares');
    expect(nameAt('if a { buy(10주) }', 'buy')).toBe('buy');
  });

  it('글자와 주석 안, 모르는 이름에는 뜨지 않는다', () => {
    expect(nameAt('plot(x, "close")', 'close')).toBeNull();
    expect(nameAt('// close', 'close')).toBeNull();
    expect(nameAt('x = mine', 'mine')).toBeNull();
  });

  it('코드가 만든 이름과 그 내용을 읽는다', () => {
    expect(ownNames('a = close\nsignal b = a > 1', false)).toEqual([{ name: 'a', body: 'close' }]);
    expect(ownNames('a = close\nsignal b = a > 1', true)).toEqual([{ name: 'a', body: 'close' }, { name: 'b', body: 'a > 1' }]);
  });
});
