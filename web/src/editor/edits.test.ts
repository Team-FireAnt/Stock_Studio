import { describe, expect, it } from 'vitest';
import { applyEdits, diff, moveRange } from './edits';

const SOURCE = `strategy "하이닉스 따라 사기"

leader = stock("SK하이닉스")
on bar_close(1m) {
    take_profit(leader, 3%)
    stop_loss(leader, 1.5%)
}
`;
/** 글자를 찾아 그 자리의 편집을 만든다 */
const at = (text: string, to: string, source = SOURCE) => {
  const start = source.indexOf(text);
  return { start, end: start + text.length, text: to };
};

describe('applyEdits', () => {
  it('한글 뒤에 있는 값도 정확히 그 자리만 바꾼다', () => {
    expect(applyEdits(SOURCE, [at('3%', '5%')])).toBe(SOURCE.replace('3%', '5%'));
    // 이모지는 UTF-16 으로 두 칸이다
    const emoji = '// 🚀 급등\nx = 3%';
    expect(applyEdits(emoji, [at('3%', '10%', emoji)])).toBe('// 🚀 급등\nx = 10%');
  });

  it('여러 편집은 주는 순서와 상관없이 같은 결과를 낸다', () => {
    const edits = [at('"SK하이닉스"', '"삼성전자"'), at('3%', '4%'), at('1.5%', '2%'), { start: 0, end: 0, text: '// 처음\n' }];
    const want = `// 처음\n${SOURCE.replace('"SK하이닉스"', '"삼성전자"').replace('3%', '4%').replace('1.5%', '2%')}`;
    expect(applyEdits(SOURCE, edits)).toBe(want);
    expect(applyEdits(SOURCE, [...edits].reverse())).toBe(want);
    expect(applyEdits(SOURCE, [edits[2]!, edits[0]!, edits[3]!, edits[1]!])).toBe(want);
  });

  it('맞닿은 편집은 받고 겹치는 편집은 거절한다', () => {
    expect(applyEdits('abcdef', [{ start: 0, end: 2, text: 'X' }, { start: 2, end: 4, text: 'Y' }])).toBe('XYef');
    // 바꾸는 자리의 앞과 뒤에 끼워 넣기
    const around = [{ start: 2, end: 4, text: '-' }, { start: 2, end: 2, text: '<' }, { start: 4, end: 4, text: '>' }];
    expect(applyEdits('abcdef', around)).toBe('ab<->ef');
    for (const second of [{ start: 2, end: 4, text: '' }, { start: 2, end: 2, text: '!' }])
      expect(() => applyEdits('abcdef', [{ start: 0, end: 3, text: '' }, second])).toThrow('겹치는');
  });

  it('같은 자리에 끼워 넣는 편집은 준 순서대로 놓인다', () => {
    const [first, second] = [{ start: 2, end: 2, text: '1' }, { start: 2, end: 2, text: '2' }];
    expect(applyEdits('abcdef', [first, second])).toBe('ab12cdef');
    expect(applyEdits('abcdef', [{ start: 2, end: 3, text: 'C' }, first, second])).toBe('ab12Cdef');
  });

  it('코드 밖이나 거꾸로 된 자리는 거절한다', () => {
    expect(() => applyEdits('abc', [{ start: 2, end: 4, text: '' }])).toThrow('코드 밖');
    expect(() => applyEdits('abc', [{ start: -1, end: 0, text: '' }])).toThrow('코드 밖');
    expect(() => applyEdits('abc', [{ start: 2, end: 1, text: '' }])).toThrow('코드 밖');
  });

  it('편집이 없으면 그대로다', () => {
    expect(applyEdits(SOURCE, [])).toBe(SOURCE);
  });
});

describe('diff', () => {
  it('값 하나가 바뀌면 그 글자만 고친다', () => {
    const start = SOURCE.indexOf('3%');
    expect(diff(SOURCE, SOURCE.replace('3%', '5%'))).toEqual([{ start, end: start + 1, text: '5' }]);
  });

  it('떨어진 줄이 바뀌면 사이의 줄은 건드리지 않는다', () => {
    const added = '    max_hold(leader, 60m)\n';
    const next = SOURCE.replace('"SK하이닉스"', '"삼성전자"').replace('}', `${added}}`);
    const edits = diff(SOURCE, next);
    expect(edits).toHaveLength(2);
    expect(edits[1]).toEqual({ start: SOURCE.indexOf('}'), end: SOURCE.indexOf('}'), text: added });
    expect(applyEdits(SOURCE, edits)).toBe(next);
  });

  it('붙어 있는 두 줄이 함께 바뀌어도 바뀐 값만 고친다', () => {
    const [three, half] = [at('3%', '12%'), at('1.5%', '2%')];
    expect(diff(SOURCE, SOURCE.replace('3%', '12%').replace('1.5%', '2%'))).toEqual([
      { start: three.start, end: three.start + 1, text: '12' }, { start: half.start, end: half.start + 3, text: '2' },
    ]);
    // 한 줄을 지우고 바로 아랫줄을 고친 때. 지운 줄이 아랫줄과 섞이지 않는다
    const next = SOURCE.replace('    take_profit(leader, 3%)\n', '').replace('1.5%', '2%');
    expect(moveRange(half, diff(SOURCE, next))).toEqual({ start: next.indexOf('2%'), end: next.indexOf('2%') + 2 });
    expect(moveRange(three, diff(SOURCE, next))).toBeNull();
  });

  it('줄 지우기, 줄 옮기기, 마지막 줄바꿈 없애기도 그대로 되살린다', () => {
    const cases = [
      '', 'x', SOURCE, SOURCE.trimEnd(), `${SOURCE}\n\n`, SOURCE.replace(/.*take_profit.*\n/, ''),
      SOURCE.split('\n').reverse().join('\n'),
    ];
    for (const a of cases) for (const b of cases) expect(applyEdits(a, diff(a, b))).toBe(b);
  });

  it('아무렇게나 섞은 줄에서도 언제나 b 가 나온다', () => {
    let seed = 7;
    const rand = (n: number) => (seed = (seed * 1103515245 + 12345) % 2 ** 31) % n;
    const words = ['가', '나나 ', '3%', '1.5% ', '(', 'abc', '🚀'];
    const line = () => Array.from({ length: rand(4) }, () => words[rand(7)]).join('');
    const text = () => Array.from({ length: rand(9) }, line).join('\n') + (rand(2) ? '\n' : '');
    for (let i = 0; i < 2000; i++) {
      const [a, b] = [text(), text()];
      expect(applyEdits(a, diff(a, b))).toBe(b);
    }
  });

  it('긴 코드가 통째로 바뀌면 낱말까지 맞춰 보지 않는다. 맞춰 볼 표가 너무 커서 화면이 멈춘다', () => {
    const line = (word: string, i: number) => `${word}${i} = ${word}(${i}, close) > ${i * 7}KRW`;
    const long = (word: string) => Array.from({ length: 700 }, (_, i) => line(word, i)).join('\n');
    const [a, b] = [long('가'), long('나')];
    expect(diff(a, b)).toHaveLength(1);
    expect(applyEdits(a, diff(a, b))).toBe(b);
  });
});

describe('moveRange', () => {
  const span = at('1.5%', '');
  /** next 로 바뀐 뒤 1.5% 자리에 있는 글자 */
  const after = (next: string) => {
    const to = moveRange(span, diff(SOURCE, next));
    return to && next.slice(to.start, to.end);
  };

  it('앞이나 뒤가 바뀌면 자리만 옮긴다', () => {
    expect(after(SOURCE.replace('하이닉스 따라', '반도체 공급사 따라'))).toBe('1.5%');
    expect(after(SOURCE.replace('3%', '12.5%'))).toBe('1.5%');
    expect(after(`${SOURCE}// 끝`)).toBe('1.5%');
  });

  it('그 자리의 글자가 바뀌면 바뀐 글자를 가리킨다', () => {
    expect(after(SOURCE.replace('1.5%', '2%'))).toBe('2%');
    expect(after(SOURCE.replace('1.5%', '11.5%'))).toBe('11.5%');
    expect(after(SOURCE.replace('1.5%', '1.5%%'))).toBe('1.5%%');
  });

  it('그 줄이 지워졌으면 null 이다', () => {
    expect(after(SOURCE.replace('    stop_loss(leader, 1.5%)\n', ''))).toBeNull();
  });
});
