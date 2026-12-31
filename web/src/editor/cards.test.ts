import { describe, expect, it } from 'vitest';
import type { Card, Check, Chip, CompileOut, Diagnostic, Span } from '../api/types';
import {
  cardsNow, isBlank, newCards, phrases, sentence, suggestions, withInner, type CardNow, type ChipNow, type Phrase,
} from './cards';
import { applyEdits } from './edits';

const CODE = `strategy "하이닉스 따라 사기"

leader = stock("000660")   // 조건을 보는 종목

on bar_close(1m) {
    entry = leader.change_from_prev_close_pct >= 3%
            and kospi.change_from_prev_close_pct > 0%
    take_profit(target, 3%)
}
`;

/** 코드에서 text 가 있는 자리. after 가 있으면 그 뒤에서 찾는다 */
function spanOf(text: string, after = ''): Span {
  const start = CODE.indexOf(text, CODE.indexOf(after));
  if (start < 0) throw new Error(`코드에 없다: ${text}`);
  const place = (at: number) => ({
    line: CODE.slice(0, at).split('\n').length, col: at - CODE.lastIndexOf('\n', at - 1),
  });
  const from = place(start);
  const to = place(start + text.length);
  return { start, end: start + text.length, ...from, end_line: to.line, end_col: to.col };
}
const chip = (kind: Chip['kind'], source: string, after: string, text: string): Chip => ({
  kind, source, text, span: spanOf(source, after),
});
const card = (id: string, section: Card['section'], parts: Card['parts'], span: Span): Card => ({
  id, section, parts, span, watch: null, remove: [], depth: 0,
});
const problem = (code: string, span: Span, check: Diagnostic['check'] = null): Diagnostic => ({
  code, severity: check ? 'error' : 'warning', message: code, hint: '', span, fixes: [], related: [], check,
});
const checks = (failed?: Check['id']): Check[] =>
  (['syntax', 'stock', 'type'] as const).map((id) => ({ id, label: id, ok: id !== failed, detail: '' }));

const stock = card(
  'c1', 'stocks', [chip('stock', '"000660"', 'leader', 'SK하이닉스'), '의 움직임을 지켜봐요'],
  spanOf('stock("000660")'),
);
const leader = card(
  'c2', 'when', ['SK하이닉스가 전날보다 ', chip('ratio', '3%', 'pct >=', '3%'), ' 이상 올랐어요'],
  spanOf('leader.change_from_prev_close_pct >= 3%'),
);
const kospi = card(
  'c3', 'when', ['코스피가 전날보다 ', chip('ratio', '0%', 'kospi', '0%'), ' 넘게 올랐어요'],
  spanOf('kospi.change_from_prev_close_pct > 0%'),
);
const profit = card(
  'c4', 'sell', ['산 가격보다 ', chip('ratio', '3%', 'take_profit', '3%'), ' 오르면 모두 팔아요'],
  spanOf('take_profit(target, 3%)'),
);
const compiled = (diagnostics: Diagnostic[] = [], failed?: Check['id']): CompileOut & { source: string } => ({
  source: CODE, ok: !diagnostics.length, name: '', interval: 1, diagnostics, checks: checks(failed),
  cards: [stock, leader, kospi, profit], watches: [], symbols: [], listing: '',
});
/** 카드에 있는 값들 */
const values = (source: string, result = compiled()) =>
  cardsNow(result, source).cards.flatMap((c) => c.parts.filter((p): p is ChipNow => typeof p !== 'string'));

describe('카드를 지금 코드에 맞추기', () => {
  it('컴파일한 코드 그대로면 컴파일러가 준 글자를 쓴다', () => {
    expect(values(CODE).map((v) => v.text)).toEqual(['SK하이닉스', '3%', '0%', '3%']);
    for (const { chip, at } of values(CODE)) expect(CODE.slice(at!.start, at!.end)).toBe(chip.source);
    expect(cardsNow(compiled(), CODE).cards.map((c) => [c.from, c.to])).toEqual([[3, 3], [6, 6], [7, 7], [8, 8]]);
  });

  it('결과가 오기 전에도 고친 값과 옮겨진 자리를 보여 준다', () => {
    const edited = CODE.replace('leader = ', '// 한글 설명 한 줄\nleader = ')
      .replace('>= 3%', '>= 12.5%').replace('> 0%', '> -1%');
    const now = values(edited);
    expect(now.map((v) => v.text)).toEqual(['SK하이닉스', '12.5%', '-1%', '3%']);
    expect(now.map((v) => edited.slice(v.at!.start, v.at!.end))).toEqual(['"000660"', '12.5%', '-1%', '3%']);
    expect(cardsNow(compiled(), edited).cards.map((c) => c.from)).toEqual([4, 7, 8, 9]);
    // 옮긴 자리에 쓰면 그 값만 바뀐다
    expect(applyEdits(edited, [{ ...now[3]!.at!, text: '5%' }])).toBe(edited.replace('target, 3%', 'target, 5%'));
  });

  it('고치는 도중이라 읽을 수 없는 값은 고치지 못하게 한다', () => {
    const [, ratio] = values(CODE.replace('>= 3%', '>= '));
    expect(ratio).toMatchObject({ text: '3%', at: null });
    const [name] = values(CODE.replace('"000660"', '"한미반도체"'));
    expect(name!.text).toBe('한미반도체');
  });

  it('지운 줄의 카드는 결과를 기다리지 않고 사라진다', () => {
    const ids = (source: string) => cardsNow(compiled(), source).cards.map((c) => c.card.id);
    expect(ids(CODE.replace('    take_profit(target, 3%)\n', ''))).toEqual(['c1', 'c2', 'c3']);
    expect(ids(CODE.replace(/\n +and kospi.*/, ''))).toEqual(['c1', 'c2', 'c4']);
    expect(ids('')).toEqual([]);
  });

  describe('카드의 지우기', () => {
    /** code 의 조건 texts 를 카드로 만든다. id 는 조건의 글자다 */
    const conditions = (code: string, texts: string[]) => {
      const spanAt = (text: string): Span => {
        const start = code.indexOf(text);
        return { start, end: start + text.length, line: 1, col: 1, end_line: 1, end_col: 1 };
      };
      const cards = texts.map((t) => card(t, 'when', [t], spanAt(t)));
      return { spanAt, result: { ...compiled(), source: code, cards } };
    };
    const ids = (cards: readonly CardNow[]) => cards.map((c) => c.card.id);

    it('비슷한 두 조건 가운데 지운 카드를 뺀다', () => {
      const code = 'e = a.close > 1KRW and a.volume > 2shares';
      const { result, spanAt } = conditions(code, ['a.close > 1KRW', 'a.volume > 2shares']);
      const first = result.cards[0]!;
      first.remove = [{ start: spanAt('a.close').start, end: spanAt('a.volume').start, text: '' }];
      expect(ids(cardsNow(result, applyEdits(code, first.remove), [first]).cards)).toEqual(['a.volume > 2shares']);
    });

    it('이름을 붙인 조건은 이름을 쓴 자리만 지워져도 바로 뺀다', () => {
      const code = 'up = a.close > 1KRW\nbig = a.volume > 2shares\nif up and big { }';
      const { result, spanAt } = conditions(code, ['a.close > 1KRW', 'a.volume > 2shares']);
      const first = result.cards[0]!;
      first.remove = [{ start: spanAt('up and').start, end: spanAt('big {').start, text: '' }];
      const after = applyEdits(code, first.remove);
      expect(after).toBe('up = a.close > 1KRW\nbig = a.volume > 2shares\nif big { }');
      expect(ids(cardsNow(result, after).cards)).toEqual(['a.close > 1KRW', 'a.volume > 2shares']); // 코드만 견주면 알 수 없다
      expect(ids(cardsNow(result, after, [first]).cards)).toEqual(['a.volume > 2shares']);
    });

    it('안에 든 조건은 그것을 쓰는 카드와 함께 지워진다', () => {
      const { result } = conditions('a b c d e', ['a', 'b', 'c', 'd', 'e']);
      [0, 2, 1, 0, 0].forEach((depth, i) => { result.cards[i]!.depth = depth; }); // d 가 c 를 쓰고 c 가 b 를 쓴다
      const { cards } = cardsNow(result, result.source);
      expect(cards.map((c) => ids(withInner(cards, c)))).toEqual([['a'], ['b'], ['b', 'c'], ['b', 'c', 'd'], ['e']]);
    });
  });

  it('값을 고치거나 다른 카드를 지워도 카드의 이름은 그대로다', () => {
    const keys = (result: CompileOut & { source: string }) => cardsNow(result, result.source).cards.map((c) => c.key);
    const before = keys(compiled());
    expect(new Set(before).size).toBe(4);
    expect(before[3]).toBe('sell take_profit(target, _) 1');
    // 컴파일러가 id 를 순서대로 붙인다고 보고, 앞의 카드 하나를 지우고 값 하나를 고친 결과를 만든다
    const shift = (span: Span, by: number): Span => ({ ...span, start: span.start + by, end: span.end + by });
    const source = CODE.replace('leader = stock("000660")   // 조건을 보는 종목\n', '').replace('target, 3%', 'target, 7%');
    const by = source.length - CODE.length;
    const cards = [leader, kospi, profit].map((c, i) => ({
      ...c, id: `c${i + 1}`, span: shift(c.span, by),
      parts: c.parts.map((p) => (typeof p === 'string' ? p : { ...p, span: shift(p.span, by) })),
    }));
    expect(keys({ ...compiled(), source, cards })).toEqual(before.slice(1));
    // 이름을 붙인 상수는 카드 밖의 줄에 적혀 있다. 그 값도 카드의 이름에 들지 않는다
    const named = { ...profit, parts: [...profit.parts, leader.parts.find((p) => typeof p !== 'string')!] };
    expect(keys({ ...compiled(), cards: [named] })).toEqual(['sell take_profit(target, _) 1']);
    // 모양이 같은 조건은 몇 번째인지로 가른다
    expect(keys({ ...compiled(), cards: [profit, profit] })).toEqual([
      'sell take_profit(target, _) 1', 'sell take_profit(target, _) 2',
    ]);
  });

  it('빼기까지 든 값은 빼기를 없애거나 다시 붙여도 바로 보인다', () => {
    const source = 'if position(target).return_pct > -3% { sell(target) }';
    const found = (text: string): Span => {
      const start = source.indexOf(text);
      return { start, end: start + text.length, line: 1, col: 1, end_line: 1, end_col: 1 };
    };
    const loss: Chip = { kind: 'ratio', source: '-3%', text: '-3%', span: found('-3%') };
    const read = (code: string) => {
      const sell = card('c1', 'sell', ['수익률이 ', loss, '보다 높음'], found('position(target).return_pct > -3%'));
      const { key, parts } = cardsNow({ ...compiled(), source, cards: [sell] }, code).cards[0]!;
      const { at } = parts[1] as ChipNow;
      return { key, says: sentence(parts), value: code.slice(at!.start, at!.end) };
    };
    const key = 'sell position(target).return_pct > _ 1';
    for (const value of ['-3%', '1.5%', '3%', '-0.5%'])
      expect(read(source.replace('-3%', value))).toEqual({ key, says: `수익률이 ${value}보다 높음`, value });
  });

  it('source 가 없는 결과는 지금 코드의 것으로 본다', () => {
    const { source: _, ...bare } = compiled();
    const now = values(CODE, bare as CompileOut & { source: string });
    expect(now.map((v) => v.text)).toEqual(['SK하이닉스', '3%', '0%', '3%']);
  });
});

describe('대화로 달라진 카드', () => {
  const kospi1 = { ...kospi, parts: ['코스피가 전날보다 ', chip('ratio', '0%', 'kospi', '1%'), ' 넘게 올랐어요'] };
  const after = (...cards: Card[]) => newCards(compiled(), { ...compiled(), cards });

  it('같은 줄에 있어도 문장이 그대로인 카드는 달라지지 않았다', () => {
    expect(after(stock, { ...leader, span: kospi.span }, kospi1, profit)).toEqual(['when 코스피가 전날보다 1% 넘게 올랐어요']);
  });

  it('새로 생긴 카드는 달라진 카드이고, 지운 카드는 남기는 것이 없다', () => {
    const sell = { ...leader, section: 'sell' as const }; // 사는 조건에 있던 문장도 파는 조건으로는 새것이다
    expect(after(leader, sell, profit)).toEqual(['sell SK하이닉스가 전날보다 3% 이상 올랐어요']);
    expect(after(stock, profit)).toEqual([]);
  });
});

describe('문제를 카드에 붙이기', () => {
  it('문제가 들어 있는 가장 작은 카드에 붙인다', () => {
    const wide = card('wide', 'when', ['둘 다 맞아요'], { ...leader.span, end: kospi.span.end });
    const found = [problem('E_UNIT', spanOf('0%', 'kospi'), 'type'), problem('W_NEVER_TRUE', leader.span)];
    const result = { ...compiled(found, 'type'), cards: [wide, leader, kospi] };
    const now = cardsNow(result, CODE);
    expect(now.cards.map((c) => c.problems.map((d) => d.code))).toEqual([[], ['W_NEVER_TRUE'], ['E_UNIT']]);
    expect(now.rest).toEqual([]);
  });

  it('같은 코드를 말하는 카드가 둘이면 고칠 값이 있는 카드에 붙인다', () => {
    const title = card('title', 'when', ['한미반도체를 사는 조건'], profit.span);
    const found = [problem('E_ORDER_LIMIT', spanOf('3%', 'take_profit'), 'order')];
    const now = cardsNow({ ...compiled(found, 'type'), cards: [title, profit] }, CODE);
    expect(now.cards.map((c) => c.problems.length)).toEqual([0, 1]);
  });

  it('문법 오류는 카드 안에 있어도 맨 위로 올린다', () => {
    const now = cardsNow(compiled([problem('E_LITERAL', spanOf('3%', 'take_profit'), 'syntax')], 'syntax'), CODE);
    expect(now.rest.map((d) => d.span.line)).toEqual([8]);
    expect(now.cards.every((c) => !c.problems.length)).toBe(true);
  });

  it('어느 카드에도 들지 않는 문제도 빠뜨리지 않는다', () => {
    const now = cardsNow(compiled([problem('E_NAME', spanOf('bar_close(1m)'), 'type')], 'type'), CODE);
    expect(now.rest.map((d) => d.code)).toEqual(['E_NAME']);
  });
});

describe('문장', () => {
  const value = (text: string): ChipNow => ({ chip: chip('number', '3', 'pct >=', text), text, at: null });

  it('값과 띄어 쓰지 않은 글자를 묶는다', () => {
    const three = value('3');
    const word = value('돌파');
    expect(phrases(['평균의 ', three, '배를 넘었어요'])).toEqual(['평균의 ', { before: '', value: three, after: '배를' }, ' 넘었어요']);
    expect(phrases(['봉에 "', word, '"라고 ', three, '으로 적어요'])).toEqual([
      '봉에 ', { before: '"', value: word, after: '"라고' }, ' ', { before: '', value: three, after: '으로' }, ' 적어요',
    ]);
    expect(phrases([three, '~', word])).toEqual([
      { before: '', value: three, after: '~' }, { before: '', value: word, after: '' },
    ]);
  });

  it('묶어도 문장은 그대로다', () => {
    const said = (p: string | Phrase) => (typeof p === 'string' ? p : p.before + p.value.text + p.after);
    for (const { parts } of cardsNow(compiled(), CODE).cards)
      expect(phrases(parts).map(said).join('')).toBe(sentence(parts));
  });
});

describe('말로 더하기', () => {
  it('아직 없는 것만 셋까지 권한다', () => {
    const code = 'if a { buy(target, 10shares) }\nstop_loss(target, 1%)';
    expect(suggestions(code)).toEqual(['3% 오르면 팔아 줘', '코스피가 전날보다 올랐을 때만 사 줘', '오늘 손실이 3만 원을 넘으면 그만 사 줘']);
    expect(suggestions(code, false)).not.toContain('코스피가 전날보다 올랐을 때만 사 줘');
    expect(suggestions(`${code}\ntake_profit(target, 3%) // kospi`)[0]).toBe('코스피가 전날보다 올랐을 때만 사 줘'); // 주석은 코드가 아니다
  });

  it('이름과 빈 틀만 있으면 아직 쓰지 않은 코드다', () => {
    const template = 'strategy "내 전략"\n\non bar_close(1m) {\n\n}\n';
    for (const code of ['', ' \n', template, `// 처음\n${template}`, 'on bar_close(5m) {'])
      expect(isBlank(code), code).toBe(true);
    const filled = template.replace('{\n', '{\n    x = 1\n');
    for (const code of [filled, 'leader = stock("SK하이닉스")', 'plot(close, name="on", color=red)', '10주'])
      expect(isBlank(code), code).toBe(false);
    expect(suggestions(template)).toEqual(suggestions(''));
    expect(suggestions(template)[0]).toMatch('한미반도체를 10주 사 줘');
  });

  it('빈 코드와 차트만 그리는 코드에도 권할 말이 있다', () => {
    expect(suggestions('  \n')).toHaveLength(3);
    expect(suggestions('plot(close, name="buy(", color=red)').some((s) => s.includes('떨어지면'))).toBe(false);
  });

  it('이미 있는 것은 권하지 않는다. 다 갖춘 코드에는 권할 것이 없다', () => {
    const volume = '거래량이 평소의 3배를 넘을 때만 사 줘';
    const trade = `guard daily_loss_limit = 1KRW
buy(a) stop_loss(a) take_profit(a) max_hold(a) highlight(a) kosdaq between_time("09:00", "10:00")`;
    expect(suggestions(trade)).toEqual([volume, '20봉 최고가를 넘으면 알려 줘', '20봉 최저가를 깨면 차트에 표시해 줘']);
    const busy = `${trade} a.volume > sma(a.volume[1], 20) * 3`;
    expect(suggestions(busy)).not.toContain(volume);
    expect(suggestions(`${busy} alert(a, "b") mark(a)`)).toEqual([]);
  });
});
