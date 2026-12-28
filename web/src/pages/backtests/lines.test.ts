import { describe, expect, it } from 'vitest';
import { compareLines, foldSame } from './lines';

const show = (before: string, after: string) =>
  compareLines(before, after).map((r) => ({ same: ' ', removed: '-', added: '+' })[r.kind] + r.text);

describe('코드 견주기', () => {
  it('바뀐 줄을 빠진 줄과 더해진 줄로 보인다', () => {
    expect(show('a\nstop_loss(target, 1.5%)\nc', 'a\nstop_loss(target, 2%)\nc')).toEqual([
      ' a', '-stop_loss(target, 1.5%)', '+stop_loss(target, 2%)', ' c',
    ]);
  });
  it('줄 번호는 저마다의 코드에서 센다', () => {
    const rows = compareLines('a\nb\nc', 'x\na\nc');
    expect(rows.map((r) => [r.text, r.before, r.after])).toEqual([
      ['x', null, 1], ['a', 1, 2], ['b', 2, null], ['c', 3, 3],
    ]);
  });
  it('같은 줄이 여럿이어도 순서를 지키며 가장 많이 남긴다', () => {
    expect(show('}\n\nif a {\n}\n', '}\n\nif b {\n}\n\nif a {\n}')).toEqual([
      ' }', ' ', '+if b {', '+}', '+', ' if a {', ' }',
    ]);
  });
  it('마지막 빈 줄의 차이는 보지 않는다', () => {
    expect(compareLines('a\n', 'a').every((r) => r.kind === 'same')).toBe(true);
  });
  it('멀리 있는 같은 줄은 접고 몇 줄인지 적는다', () => {
    const before = ['1', '2', '3', '4', '5', '6', '7'].join('\n');
    const folded = foldSame(compareLines(before, before.replace('5', '다섯')), 1);
    expect(folded.map((r) => (typeof r === 'number' ? r : r.text))).toEqual([3, '4', '5', '다섯', '6', 1]);
  });
});
