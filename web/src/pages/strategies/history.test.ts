import { describe, expect, it } from 'vitest';
import { begin, change, redo, undo, type History } from './history';

/** [글자, 시각] 을 차례로 친다 */
const type = (h: History, keys: [string, number][]) => keys.reduce((now, [text, at]) => change(now, text, true, at), h);

describe('되돌리기', () => {
  it('이어서 친 글자는 한 번에 되돌아가고, 쉬었다 친 글자는 따로 되돌아간다', () => {
    const h = type(begin('a'), [['ab', 0], ['abc', 300], ['abcd', 900], ['abcd!', 5_000]]);
    expect(undo(h).now).toBe('abcd');
    expect(undo(undo(h)).now).toBe('a');
    expect(undo(undo(undo(h))).now).toBe('a');
  });

  it('카드와 AI 가 고친 것은 바로 이어져도 하나씩 되돌아간다', () => {
    const h = change(change(begin('3%'), '4%', false, 0), '5%', false, 10);
    expect(undo(h).now).toBe('4%');
    expect(redo(undo(h)).now).toBe('5%');
    // 글자를 친 바로 뒤에 AI 가 고쳤으면 친 글자까지 함께 사라지지 않는다
    const asked = change(type(begin('a'), [['ab', 0]]), 'AI', false, 100);
    expect(undo(asked).now).toBe('ab');
  });

  it('되돌린 뒤에 새로 고치면 다시 할 것이 없다', () => {
    const h = change(undo(change(begin('1'), '2', false, 0)), '3', false, 10);
    expect(h.future).toEqual([]);
    expect(redo(h)).toBe(h);
    expect(undo(h).now).toBe('1');
  });

  it('편집기가 스스로 되돌린 것도 한 단계 되돌린 것으로 본다', () => {
    const h = change(change(begin('1'), '2', false, 0), '3', false, 10);
    const back = change(h, '2', true, 20);
    expect(back).toMatchObject({ past: ['1'], now: '2', future: ['3'] });
    expect(change(back, '3', true, 30)).toMatchObject({ past: ['1', '2'], now: '3', future: [] });
  });

  it('바뀐 것이 없으면 그대로다', () => {
    const h = begin('a');
    expect(change(h, 'a', true, 0)).toBe(h);
    expect(undo(h)).toBe(h);
  });
});
