import { api } from '../../../api/client';
import { createSavedStore, createStore, useStore } from '../../../state/store';
import { randomName } from './words';

const isText = (v: unknown): v is string => typeof v === 'string';

/** 글과 댓글에 적는 이름. 로그인이 없어서 이 브라우저에 남긴다 */
export const myName = createSavedStore('stock-studio.community-name', '', isText);
/** 비워 두면 이름을 지어 준다 */
export const fillName = () => myName.get().trim() === '' && myName.set(randomName());
fillName();

export interface Draft {
  text: string;
  /** 서버의 답을 기다리는 중 */
  sending?: boolean;
  /** 올리지 못한 까닭 */
  failed?: string;
}
const EMPTY: Draft = { text: '' };

/**
 * 쓰다 만 글. 보낼 주소마다 하나다. 탭을 옮겨도 남고, 차트 아래의 작은 창과 커뮤니티 탭이 함께 쓴다.
 * 보내는 중이라는 것도 여기에 남긴다. 칸에 두면 탭을 옮겼다 왔을 때 잊어버려서 같은 글이 두 번 올라간다.
 */
const drafts = createStore<Record<string, Draft>>({});
const put = (path: string, draft: Draft) => drafts.set((all) => ({ ...all, [path]: draft }));

export const draftOf = (path: string): Draft => drafts.get()[path] ?? EMPTY;
export const useDraft = (path: string): Draft => useStore(drafts)[path] ?? EMPTY;
export const write = (path: string, text: string) => put(path, { text });
export const dropDraft = (path: string) => put(path, EMPTY);

/** 쓴 것을 올리고 비운다. 올렸으면 true 이다. ready 는 보내기 전에 끝나야 할 일이다 */
export async function send(path: string, ready?: () => Promise<void>): Promise<boolean> {
  const { text, sending } = draftOf(path);
  if (sending) return false;
  fillName();
  put(path, { text, sending: true });
  try {
    await ready?.();
    await api.post(path, { name: myName.get(), text });
    dropDraft(path);
    return true;
  } catch (e) {
    put(path, { text, failed: e instanceof Error ? e.message : String(e) });
    return false;
  }
}
