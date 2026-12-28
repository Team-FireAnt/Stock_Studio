import { api } from '../../../api/client';
import type { AskReply } from '../../../api/types';
import { createStore, type Store } from '../../../state/store';

/** 물음 하나와 그 답. 둘 다 없으면 답을 기다리는 중이다 */
export interface Turn {
  question: string;
  reply?: AskReply;
  error?: string;
}

/** 종목마다 나눈 이야기. 다른 탭에 다녀와도 남아 있고, 새로 고치면 사라진다 */
const talks = new Map<string, Store<readonly Turn[]>>();

export function talkOf(symbol: string): Store<readonly Turn[]> {
  let talk = talks.get(symbol);
  if (!talk) talks.set(symbol, (talk = createStore<readonly Turn[]>([])));
  return talk;
}

export const isWaiting = (turns: readonly Turn[]) => turns.some((t) => !t.reply && !t.error);

/** 묻는다. 앞의 답을 기다리는 동안에는 새로 묻지 않는다. 실패한 물음을 다시 보내면 그 자리를 바꾼다 */
export async function ask(symbol: string, question: string): Promise<void> {
  const talk = talkOf(symbol);
  if (isWaiting(talk.get())) return;
  const turn: Turn = { question };
  const last = talk.get().at(-1);
  const again = last?.error !== undefined && last.question === question;
  talk.set((turns) => [...(again ? turns.slice(0, -1) : turns), turn]);
  const done = await api.post<AskReply>('/ai/ask', { symbol, question }).then(
    (reply): Turn => ({ question, reply }),
    (e: unknown): Turn => ({ question, error: e instanceof Error ? e.message : String(e) }),
  );
  talk.set((turns) => turns.map((t) => (t === turn ? done : t)));
}

export const clearTalk = (symbol: string) => talkOf(symbol).set([]);
