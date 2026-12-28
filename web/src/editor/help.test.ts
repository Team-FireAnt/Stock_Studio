import { CompletionContext } from '@codemirror/autocomplete';
import { EditorState } from '@codemirror/state';
import { describe, expect, it } from 'vitest';
import type { Word } from '../api/types';
import { complete, ownNames, wordAt } from './help';
import { alchemy } from './language';

/** 서버의 사전(GET /alchemy/dictionary)에 있는 낱말 몇 개 */
const word = (kind: Word['kind'], name: string, signature = name, snippet = name): Word => ({
  name, kind, signature, doc: '', type: '', v0: true, snippet, example: '',
});
const WORDS = [
  word('keyword', 'if', 'if 조건 { }'), word('keyword', 'and', '조건 and 조건'),
  word('keyword', 'guard', 'guard daily_loss_limit = 30000KRW'),
  word('object', 'stock'), word('object', 'kospi', 'kospi.change_from_prev_close_pct'),
  word('field', 'close'), word('field', 'volume'), word('field', 'change_from_prev_close_pct'),
  word('field', 'stock.ticker'), word('field', 'market.name'), word('field', 'suppliers', '종목.suppliers'),
  word('field', 'members', 'theme("이름").members'), word('field', 'quantity', 'position(종목).quantity'),
  word('field', 'held', 'position(종목).held'),
  word('function', 'sma', 'sma(값, 봉 수)', 'sma(${1:close}, ${2:20})'),
  word('function', 'stock', 'stock("종목명")', 'stock("${1:삼성전자}")'),
  word('action', 'buy', 'buy(종목, 수량이나 금액, max_slip=0.5%)', 'buy(${1:target}, ${2:10shares})'),
  word('param', 'max_slip', 'max_slip=0.5%', 'max_slip=${1:0.5%}'),
  word('param', 'color', 'color=orange', 'color=${1:orange}'),
  word('param', 'daily_loss_limit', 'guard daily_loss_limit = 30000KRW', 'daily_loss_limit = ${1:30000KRW}'),
  word('color', 'yellow'), word('color', 'red'),
];
const PLAIN = ['close', 'volume', 'change_from_prev_close_pct'];

/** 코드의 | 자리에 커서를 두고 자동완성을 부른다 */
function at(code: string, explicit = false) {
  const pos = code.indexOf('|');
  const state = EditorState.create({ doc: code.replace('|', ''), extensions: alchemy });
  const found = complete(WORDS)(new CompletionContext(state, pos, explicit));
  return found && { from: found.from, names: found.options.map((o) => o.label) };
}

describe('자동완성', () => {
  it('점 뒤에는 앞의 것이 가진 값만 나온다', () => {
    const stock = [...PLAIN, 'ticker', 'suppliers'];
    expect(at('a = leader.|')).toEqual({ from: 11, names: stock });
    expect(at('a = leader.cl|')).toEqual({ from: 11, names: stock });
    expect(at('a = stock.|')!.names).toEqual(stock);
    expect(at('a = kospi.|')!.names).toEqual(['change_from_prev_close_pct']);
    expect(at('a = market.|')!.names).toEqual(['name']);
    expect(at('a = position(target).|')!.names).toEqual(['quantity', 'held']);
    expect(at('a = theme("2차전지(소재)").|')!.names).toEqual(['members']);
  });

  it('이름 붙인 인자와 guard 뒤에는 쓸 수 있는 것만 나온다', () => {
    expect(at('plot(close, color=|)')!.names).toEqual(['yellow', 'red']);
    expect(at('plot(close, color=ye|)')).toEqual({ from: 18, names: ['yellow', 'red'] });
    expect(at('buy(top(picks, 2, by=|))')!.names).toEqual(PLAIN);
    expect(at('guard |')!.names).toEqual(['daily_loss_limit']);
  });

  it('다른 자리에는 거기에 올 수 있는 낱말과 이 코드에서 만든 이름이 나온다', () => {
    const values = ['and', 'stock', 'kospi', ...PLAIN, 'stock.ticker', 'market.name', 'sma', 'stock'];
    const code = 'trigger = close > 1KRW\nfn gap(a, b) = a - b\n';
    expect(at(`${code}x = c|\nlater = 1`)!.names).toEqual([...values, 'trigger', 'gap']);
    expect(at('buy(target, m|')!.names).toEqual([...values, 'max_slip', 'color']);
    for (const start of ['i|', 'if a { b|'])
      expect(at(start)!.names, start).toEqual(expect.arrayContaining(['if', 'buy', 'guard', ...values]));
  });

  it('글자, 주석, 숫자에서는 끼어들지 않는다', () => {
    expect(at('name = "clo|"')).toBeNull();
    expect(at('a = 1 // clo|')).toBeNull();
    expect(at('a = 3.|')?.names ?? []).toEqual([]);
    expect(at('a = |')).toBeNull();
    expect(at('a = |', true)!.names).toContain('close');
  });

  it('한글 이름도 찾고, 신호의 이름은 차트 문장에서만 권한다', () => {
    const code = '급등 = (a + b) >= 3%\nsignal 매수 = 급등\nx == 1\nfn 차이(a, b) = a - b';
    const [variable, fn] = [{ name: '급등', body: '(a + b) >= 3%' }, { name: '차이', body: '(a, b)' }];
    expect(ownNames(code, false)).toEqual([variable, fn]);
    expect(ownNames(code, true)).toEqual([variable, { name: '매수', body: '급등' }, fn]);
    expect(at('급등 = close > 1KRW\n급|')).toMatchObject({ from: 18 });
    expect(at('signal 급등 = close > 1KRW\na = 급|')!.names).not.toContain('급등');
    expect(at('signal 급등 = close > 1KRW\nalert(급|')!.names).toContain('급등');
  });
});

describe('설명', () => {
  const hover = (code: string) => {
    const pos = code.indexOf('|');
    const state = EditorState.create({ doc: code.replace('|', ''), extensions: alchemy });
    return wordAt(WORDS, state, pos, 1)?.word.signature;
  };

  it('마우스 아래의 낱말을 찾는다', () => {
    expect(hover('a = s|ma(close, 20)')).toBe('sma(값, 봉 수)');
    expect(hover('a = sma(|close, 20)')).toBe('close');
    expect(hover('a = leader.vol|ume')).toBe('volume');
    expect(hover('a = stock.tick|er')).toBe('stock.ticker');
    expect(hover('a = position(target).he|ld >= 30m')).toBe('position(종목).held');
    expect(hover('plot(close, color=r|ed)')).toBe('red');
    expect(hover('guard daily_loss|_limit = 1KRW')).toBe('guard daily_loss_limit = 30000KRW');
  });

  it('이름이 같은 두 낱말은 괄호가 뒤따르는지로 가른다', () => {
    expect(hover('a = sto|ck("한미반도체")')).toBe('stock("종목명")');
    expect(hover('a = sto|ck.close')).toBe('stock');
  });

  it('글자와 주석 안, 모르는 이름, 다른 뜻으로 쓴 이름에는 뜨지 않는다', () => {
    for (const code of ['a = "sm|a"', '// sm|a', 'le|ader = 1', 'a = leader.b|uy', 're|d = 1', 'a = 1|0'])
      expect(hover(code), code).toBeUndefined();
  });
});
