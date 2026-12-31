import { describe, expect, it, vi } from 'vitest';
import type { CompileOut, Diagnostic } from '../../api/types';
import type { StrategyFile } from './file';
import {
  apply, ask, askAgain, chatOf, judge, justChanged, moveChat, stillAsked, turnsOf, type Answer, type Change, type Message,
} from './talk';

const post = vi.hoisted(() => vi.fn());
vi.mock('../../api/client', async (load) => ({ ...(await load<object>()), api: { post } }));

const problem = ([code, severity, line]: [code: string, severity: Diagnostic['severity'], line: number]) =>
  ({ code, severity, message: `${code} 문장`, span: { line } });
const compiled = (...problems: Parameters<typeof problem>[0][]) =>
  ({ diagnostics: problems.map(problem), cards: ['그대로', '새 조건'].map(card) }) as CompileOut;
const card = (text: string) => ({ section: 'when', parts: [text] });
const was = { cards: ['그대로', '없어진 조건'].map(card) } as CompileOut;
const reply = (source: string | null) => ({ source, changed: [3, 4] });

describe('AI 가 준 코드를 넣을지', () => {
  it('컴파일되면 넣고, 넣기 전의 코드를 기억한다', () => {
    expect(judge(reply('새것'), was, compiled(['W_NO_DATA', 'warning', 2]), '옛것', '옛것')).toEqual({
      before: '옛것', after: '새것', lines: [3, 4], cards: ['when 새 조건'], state: 'applied', draft: false, errors: [],
    });
  });
  it('손절만 빠진 초안은 넣는다', () => {
    const change = judge(reply('새것'), was, compiled(['E_STOP_LOSS', 'error', 9]), '옛것', '옛것');
    expect(change).toMatchObject({ state: 'applied', draft: true, errors: [] });
  });
  it('다른 오류가 있으면 넣지 않고 그 오류만 적는다', () => {
    const change = judge(reply('새것'), was, compiled(['E_STOP_LOSS', 'error', 9], ['E_NAME', 'error', 5]), '옛것', '옛것');
    expect(change).toMatchObject({ state: 'broken', errors: [{ line: 5, message: 'E_NAME 문장' }] });
    expect(askAgain(change!)).toContain('5행: E_NAME 문장');
  });
  it('기다리는 동안 사용자가 고쳤으면 덮어쓰지 않는다', () => {
    expect(judge(reply('새것'), was, compiled(), '옛것', '사용자가 고침')).toMatchObject({ state: 'late', before: '사용자가 고침' });
  });
  it('바뀐 코드가 없으면 아무것도 하지 않는다', () => {
    expect(judge(reply(null), was, null, '옛것', '옛것')).toBeNull();
    expect(judge(reply('옛것'), was, compiled(), '옛것', '옛것')).toBeNull();
  });
});

const user = (text: string, failed?: string): Message => ({ role: 'user', text, failed });
const answer = (text: string, state?: Change['state']): Answer => ({
  role: 'assistant', text, questions: [], unsupported: [], provider: 'rules',
  change: state ? { before: '', after: text, lines: [2], cards: ['when 새 조건'], state, draft: false, errors: [] } : null,
});

describe('함께 보내는 대화', () => {
  it('답을 받지 못한 말은 빼고 주고받은 것만 보낸다', () => {
    expect(turnsOf([user('가'), answer('나'), user('실패', '서버 꺼짐'), user('다'), answer('라'), user('기다림')])).toEqual([
      { role: 'user', text: '가' }, { role: 'assistant', text: '나' },
      { role: 'user', text: '다' }, { role: 'assistant', text: '라' },
    ]);
  });
  it('길면 최근 것만, 물음부터 보낸다', () => {
    const long = Array.from({ length: 20 }, (_, i) => [user(`q${i}`), answer(`a${i}`)]).flat();
    const turns = turnsOf(long);
    expect(turns).toHaveLength(12);
    expect(turns[0]).toEqual({ role: 'user', text: 'q14' });
    // 짝이 어긋나 답으로 시작하게 되면 그 답은 뺀다
    expect(turnsOf([...long, answer('덧붙임')])[0]?.role).toBe('user');
  });
});

describe('방금 바뀐 것', () => {
  const saved = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => saved.set(k, v),
    removeItem: (k: string) => saved.delete(k),
  });
  const file = { key: '1-500', source: '사용자가 고침', edit: vi.fn() } as unknown as StrategyFile;

  it('미뤄 둔 답을 넣으면 그 답의 줄과 카드이고, 되돌릴 코드는 넣기 바로 전의 것이다', () => {
    const late = answer('새것', 'late');
    chatOf('1-500').set([user('바꿔 줘'), late]);
    apply(file, late);
    expect(file.edit).toHaveBeenCalledExactlyOnceWith('새것');
    expect(chatOf('1-500').get()[1]?.change).toMatchObject({ state: 'applied', before: '사용자가 고침' });
    expect(justChanged(chatOf('1-500').get(), '새것')).toMatchObject({ lines: [2], cards: ['when 새 조건'] });
    expect(justChanged(chatOf('1-500').get(), '새것을 또 고침')).toBeUndefined();
  });
  it('새 전략으로 옮긴 대화는 이어지고 옛 자리에는 남지 않는다', () => {
    chatOf('2-500').set([user('바꿔 줘')]);
    moveChat('2-500', '3-700');
    expect(chatOf('3-700').get()).toEqual([user('바꿔 줘')]);
    expect([...saved.keys()].filter((k) => /\.[23]-/.test(k))).toEqual(['stock-studio.strategy-chat.3-700']);
  });
  it('다시 연 화면에 남아 있던 답은 방금 바뀐 것이 아니다', () => {
    expect(justChanged([user('바꿔 줘'), answer('새것', 'applied')], '새것')).toBeUndefined();
  });
});

it('보기를 골라 하나를 답하면 나머지 물음은 다음 답에 이어진다', () => {
  const question = (id: string, text: string) => ({ id, text, options: [{ label: id, message: `${id} 답` }] });
  const [sell, slip, unfilled] = [question('sell', '언제'), question('slip', '얼마나'), question('unfilled', '안 팔리면')];
  const answer = { role: 'assistant', text: '', change: null, questions: [sell, slip, unfilled] } as unknown as Answer;
  expect(stillAsked(answer, 'sell 답', [])).toEqual([slip, unfilled]);
  expect(stillAsked(answer, 'slip 답', [sell])).toEqual([sell, unfilled]); // 서버가 다시 물은 것은 한 번만 나온다
  expect(stillAsked(answer, '다른 말을 했다', [])).toEqual([]);
  expect(stillAsked(undefined, 'sell 답', [slip])).toEqual([slip]);
});

it('바로 앞의 답이 되물은 것을 함께 보내서, 짧은 답도 그 물음과 이어 읽게 한다', async () => {
  const file = { key: '4-900', source: '코드' } as unknown as StrategyFile;
  const questions = [{ id: 'when', text: '언제 살까요?', options: [{ label: '3% 오르면', message: '3% 오르면 사 줘' }] }];
  post.mockImplementation(async (path: string) =>
    path === '/ai/strategy' ? { ...reply(null), reply: '답', questions: [], unsupported: [], provider: 'rules' } : was);
  const sent = () => post.mock.calls.filter(([path]) => path === '/ai/strategy').map(([, body]) => body);
  chatOf(file.key).set([user('사 줘'), { ...answer('언제 살까요?'), questions }]);
  await ask(file, '5% 오르면', '005930');
  expect(sent().at(-1)).toMatchObject({ message: '5% 오르면', source: '코드', symbol: '005930', asked: questions });
  expect(sent().at(-1).history).toHaveLength(2); // 이번 말은 message 로만 간다
  await ask(file, '고마워', '005930');
  expect(sent().at(-1).asked).toEqual([]);
});
