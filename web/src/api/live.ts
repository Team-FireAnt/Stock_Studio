import { useEffect, useRef } from 'react';
import type { Channels } from './types';

/**
 * 서버가 먼저 보내 주는 값을 듣는 자리. 지금은 이 채널들을 보내 주는 곳이 없어서 아무것도 오지 않는다.
 * 장중 봉과 호가는 시세 서버의 /live 에서 따로 받는다(liveCandles.ts).
 */
export type LiveState = 'connecting' | 'open' | 'lost';

const rereaders = new Set<() => void>();

/** 채널을 듣는다. 보내 주는 곳이 없어 불리지 않는다. 돌려준 함수를 부르면 그만 듣는다. */
export function listen<K extends keyof Channels & string>(_channel: K, _handler: (data: Channels[K]) => void): () => void {
  return () => {};
}

/** 끊겼다가 다시 이어졌을 때와 거래일이 바뀌었을 때 부른다. 그 사이에 놓친 것을 다시 읽는 데 쓴다. */
export function onReconnect(f: () => void): () => void {
  rereaders.add(f);
  return () => void rereaders.delete(f);
}

/** 화면마다 읽어 둔 것을 모두 다시 읽게 한다 */
export const rereadAll = () => rereaders.forEach((f) => f());

/** 컴포넌트가 떠 있는 동안 채널을 듣는다. channel 이 null 이면 쉰다. */
export function useChannel<K extends keyof Channels & string>(channel: K | null, handler: (data: Channels[K]) => void) {
  const latest = useRef(handler);
  useEffect(() => {
    latest.current = handler;
  });
  useEffect(() => (channel === null ? undefined : listen(channel, (d) => latest.current(d))), [channel]);
}

/** 여러 채널을 한꺼번에 듣는다. 순위 표처럼 줄마다 채널이 다를 때 쓴다. */
export function useChannels<K extends keyof Channels & string>(channels: K[], handler: (channel: K, data: Channels[K]) => void) {
  const latest = useRef(handler);
  useEffect(() => {
    latest.current = handler;
  });
  const key = channels.join(' ');
  useEffect(() => {
    const offs = (key ? (key.split(' ') as K[]) : []).map((c) => listen(c, (d) => latest.current(c, d)));
    return () => offs.forEach((f) => f());
  }, [key]);
}

export const useLiveState = (): LiveState => 'open';

/** 서버의 말을 마지막으로 들은 때(이 컴퓨터의 시각, 밀리초) */
export const lastHeard = () => Date.now();
