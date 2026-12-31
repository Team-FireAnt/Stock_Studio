import { api } from '../../api/client';
import { compileSource } from '../../api/compile';
import type { AiStrategyReply, AiStrategyRequest, ChatTurn, CompileOut } from '../../api/types';
import { newCards } from '../../editor/cards';
import { createSavedStore, createStore, useStore, type Store } from '../../state/store';
import type { StrategyFile } from './file';

/** AI 가 준 코드로 바뀐 것 */
export interface Change {
  /** 넣기 바로 전의 코드. 되돌리기에 쓴다 */
  before: string;
  after: string;
  /** 새로 생기거나 바뀐 줄 번호. after 를 기준으로 센다 */
  lines: number[];
  /** 새로 생기거나 달라진 조건 카드. newCards 의 결과다 */
  cards: string[];
  /** applied 코드에 넣었다. broken 오류가 있어서 넣지 않았다. late 답을 기다리는 동안 코드가 바뀌어서 넣지 않았다 */
  state: 'applied' | 'broken' | 'late';
  /** 손절이 빠져서 아직 돌릴 수 없는 초안 */
  draft: boolean;
  /** 넣지 못하게 막은 오류 */
  errors: { line: number; message: string }[];
}

export interface Question {
  role: 'user';
  text: string;
  /** 답을 받지 못한 까닭. 사용자가 그만 기다렸으면 null */
  failed?: string | null;
  change?: undefined;
}
export interface Answer extends Pick<AiStrategyReply, 'questions' | 'unsupported' | 'provider'> {
  role: 'assistant';
  text: string;
  change: Change | null;
}
export type Message = Question | Answer;

// ---- 판단 --------------------------------------------------------------------

/**
 * AI 가 준 코드를 어떻게 할지. asked 는 물어볼 때의 코드, now 는 답이 온 때의 코드다.
 * was 는 물어볼 때의 코드를, compiled 는 AI 가 준 코드를 컴파일한 결과다.
 * 컴파일되지 않는 코드는 넣지 않는다. 다만 손절이 빠진 것은 대화로 채워 가는 중이므로 넣고, 편집기가 알린다.
 */
export function judge(
  reply: Pick<AiStrategyReply, 'source' | 'changed'>, was: CompileOut, compiled: CompileOut | null,
  asked: string, now: string,
): Change | null {
  const { source } = reply;
  if (source === null || compiled === null || source === asked) return null;
  const wrong = compiled.diagnostics.filter((d) => d.severity === 'error');
  const errors = wrong.filter((d) => d.code !== 'E_STOP_LOSS').map((d) => ({ line: d.span.line, message: d.message }));
  const state = errors.length ? 'broken' : now === asked ? 'applied' : 'late';
  return {
    before: now, after: source, lines: reply.changed, cards: newCards(was, compiled),
    state, draft: wrong.length > errors.length, errors,
  };
}

/** 앞의 대화를 이만큼만 함께 보낸다 */
const TURNS = 12;
/** 함께 보낼 앞의 대화. 답을 받지 못한 말은 뺀다 */
export function turnsOf(messages: readonly Message[]): ChatTurn[] {
  const answered = messages.filter((m, i) => m.role === 'assistant' || messages[i + 1]?.role === 'assistant');
  const turns = answered.slice(-TURNS).map(({ role, text }) => ({ role, text }));
  return turns[0]?.role === 'assistant' ? turns.slice(1) : turns; // 물음 없이 답으로 시작하지 않는다
}

/** 이 말이 되물은 것 */
const questionsIn = (message: Message | undefined) => (message?.role === 'assistant' ? message.questions : []);

/**
 * 새 답과 함께 보일 물음. 서버는 정할 것을 한꺼번에 묻고 같은 것을 다시 묻지 않는다. 보기를 골라 하나를 답했으면
 * 나머지를 이어서 보인다. before 는 앞의 답, text 는 사용자가 한 말, asked 는 새 답이 물은 것이다.
 */
export function stillAsked(before: Message | undefined, text: string, asked: Answer['questions']): Answer['questions'] {
  const all = questionsIn(before);
  const picked = all.find((q) => q.options.some((o) => o.message === text));
  if (!picked) return asked;
  const known = (q: Answer['questions'][number]) => asked.some((a) => a.id === q.id || a.text === q.text);
  return [...asked, ...all.filter((q) => q !== picked && !known(q))];
}

/** 이번에 화면을 연 뒤에 넣은 것. 다시 연 화면에서는 방금 바뀐 것이 아니다 */
const fresh = new WeakSet<Change>();
/** AI 가 방금 바꾼 것. 그 뒤에 코드를 고쳤으면 줄 번호가 맞지 않으므로 없다 */
export function justChanged(messages: readonly Message[], source: string): Change | undefined {
  const change = messages.findLast((m) => m.role === 'assistant' && m.change?.state === 'applied')?.change;
  return change && fresh.has(change) && change.after === source ? change : undefined;
}

/** 되지 않은 답을 다시 부탁하는 말 */
export const askAgain = ({ errors }: Change) =>
  `방금 준 코드는 컴파일되지 않아서 넣지 않았어. ${errors.map((e) => `${e.line}행: ${e.message}`).join(' ')} 고쳐서 다시 해 줘.`;

// ---- 기억하기 -----------------------------------------------------------------

/** 전략마다 이만큼의 말만 남긴다 */
const KEPT = 80;
const PREFIX = 'stock-studio.strategy-chat.';
const isMessage = (m: Partial<Message> | null) =>
  typeof m?.text === 'string' && (m.role === 'user' || (m.role === 'assistant' && Array.isArray(m.questions)));
const isMessages = (v: unknown): v is Message[] => Array.isArray(v) && v.every(isMessage);

const chats = new Map<string, Store<Message[]>>();
/** 전략마다 따로 이 브라우저에 남는 대화. key 는 StrategyFile 의 key 다 */
export function chatOf(key: string): Store<Message[]> {
  let chat = chats.get(key);
  if (!chat) chats.set(key, (chat = createSavedStore<Message[]>(PREFIX + key, [], isMessages)));
  return chat;
}
const add = (chat: Store<Message[]>, message: Message) => chat.set((list) => [...list, message].slice(-KEPT));

/** 답을 기다리는 전략들과, 그만 기다리게 하는 손잡이 */
const waiting = createStore<ReadonlyMap<string, AbortController>>(new Map());
export const useWaiting = (key: string) => useStore(waiting).has(key);
export const stopWaiting = (key: string) => waiting.get().get(key)?.abort();

export function clearChat(key: string) {
  stopWaiting(key);
  chatOf(key).set([]);
}
export function forgetChat(key: string) {
  clearChat(key);
  chats.delete(key);
  localStorage.removeItem(PREFIX + key);
}
/** 다른 곳에서 지운 전략을 새로 저장하면 대화도 새 전략에서 이어 간다 */
export function moveChat(from: string, to: string) {
  chatOf(to).set(chatOf(from).get());
  forgetChat(from);
}

// ---- 묻고 답하기 ----------------------------------------------------------------

/** 코드에 넣는다. 줄 표시가 새 코드에 붙도록, 대화에 더하기 전에 부른다 */
function put(file: StrategyFile, change: Change) {
  fresh.add(change);
  file.edit(change.after);
}

/** 말로 부탁하고 답을 대화에 더한다. 화면을 옮겨도 답은 그 전략의 대화와 코드에 들어간다 */
export async function ask(file: StrategyFile, text: string, symbol: string): Promise<void> {
  if (waiting.get().has(file.key)) return;
  const chat = chatOf(file.key);
  const control = new AbortController();
  const asked = file.source;
  const before = chat.get().at(-1);
  const request: AiStrategyRequest = {
    message: text, source: asked, symbol, history: turnsOf(chat.get()), asked: questionsIn(before),
  };
  add(chat, { role: 'user', text });
  waiting.set((map) => new Map(map).set(file.key, control));
  try {
    const compile = (source: string) => compileSource(source, symbol, control.signal);
    const [reply, was] = await Promise.all([
      api.post<AiStrategyReply>('/ai/strategy', request, control.signal),
      compile(asked),
    ]);
    const { source } = reply;
    // 무엇을 코드에 넣을지는 언제나 컴파일러의 결과로 정한다
    const compiled = source === null ? null : (reply.compile ?? (await compile(source)));
    const change = judge(reply, was, compiled, asked, file.source);
    if (change?.state === 'applied') put(file, change);
    const { unsupported, provider } = reply;
    const questions = stillAsked(before, text, reply.questions);
    add(chat, { role: 'assistant', text: reply.reply, questions, unsupported, provider, change });
  } catch (e) {
    const failed = control.signal.aborted ? null : e instanceof Error ? e.message : String(e);
    chat.set((list) => list.map((m, i) => (i === list.length - 1 && m.role === 'user' ? { ...m, failed } : m)));
  } finally {
    waiting.set((map) => new Map([...map].filter(([key]) => key !== file.key)));
  }
}

/** 답을 받지 못한 마지막 말을 다시 보낸다 */
export function askLast(file: StrategyFile, symbol: string) {
  const chat = chatOf(file.key);
  const last = chat.get().at(-1);
  if (last?.role !== 'user') return;
  chat.set((list) => list.slice(0, -1));
  void ask(file, last.text, symbol);
}

/** 미뤄 둔 답의 코드를 사용자가 골라서 넣는다 */
export function apply(file: StrategyFile, answer: Answer) {
  const { change } = answer;
  if (!change) return;
  const applied: Change = { ...change, before: file.source, state: 'applied' };
  put(file, applied);
  chatOf(file.key).set((list) => list.map((m) => (m === answer ? { ...answer, change: applied } : m)));
}
