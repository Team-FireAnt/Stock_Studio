import { useEffect, useRef, useSyncExternalStore } from 'react';
import type { Channels } from './types';

/**
 * 서버와 이어진 WebSocket 하나를 모든 화면이 함께 쓴다.
 * 채널마다 듣는 곳의 수를 세어, 처음 듣는 순간 구독하고 마지막으로 듣던 곳이 사라지면 끊는다.
 */
type Handler = (data: unknown) => void;
export type LiveState = 'connecting' | 'open' | 'lost';

const handlers = new Map<string, Set<Handler>>();
const rereaders = new Set<() => void>();
const stateListeners = new Set<() => void>();
let socket: WebSocket | null = null;
let state: LiveState = 'connecting';
let tries = 0;
let retry: ReturnType<typeof setTimeout> | undefined;
let everOpened = false;
/** 서버의 말을 마지막으로 들은 때(이 컴퓨터의 시각, 밀리초). 화면의 숫자는 이때까지의 것이다 */
let heardAt = Date.now();
/** 이 연결을 시작한 때. 이으려고 했는데 답이 없는 것도 조용한 것이다 */
let triedAt = 0;

/** 서버는 5초마다 상태를 보낸다. 이어져 있는 것처럼 보여도 이만큼(ms) 조용하면 서버가 멈췄거나 길이 끊긴 것이다 */
const SILENT = 16_000;

function setState(next: LiveState) {
  state = next;
  stateListeners.forEach((f) => f());
}

function send(op: 'sub' | 'unsub', ch: string[]) {
  if (ch.length && socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ op, ch }));
}

/** 듣는 곳 하나가 실패해도 나머지는 값을 받는다. 실패는 숨기지 않고 콘솔에 남긴다 */
function tell(f: Handler, d: unknown) {
  try {
    f(d);
  } catch (e) {
    reportError(e);
  }
}

function connect() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  socket = ws;
  triedAt = Date.now();
  ws.onopen = () => {
    if (socket !== ws) return;
    heardAt = Date.now();
    const missed = everOpened || tries > 0; // 처음부터 못 이은 동안에도 놓친 것이 있을 수 있다
    tries = 0;
    everOpened = true;
    setState('open');
    send('sub', [...handlers.keys()]);
    if (missed) rereadAll();
  };
  ws.onmessage = (e) => {
    if (socket !== ws) return; // 버린 연결에 밀려 있던 옛 값이 뒤늦게 왔다
    heardAt = Date.now();
    for (const { ch, d } of JSON.parse(e.data as string) as { ch: string; d: unknown }[]) handlers.get(ch)?.forEach((f) => tell(f, d));
  };
  ws.onclose = () => {
    if (socket !== ws) return;
    socket = null;
    setState('lost');
    retry = setTimeout(connect, Math.min(5_000, 1_000 * 2 ** tries++));
  };
}

/** 조용한 연결을 버리고 새로 잇는다. 멈춘 서버는 닫자는 말에도 답하지 않으므로 닫히기를 기다리지 않는다 */
function renewIfSilent() {
  if (!socket || Date.now() - Math.max(heardAt, triedAt) < SILENT) return;
  const old = socket;
  tries += 1; // 그동안 놓친 것이 있으니 이어지면 다시 읽게 한다
  setState('lost');
  connect();
  old.close();
}

/** 다른 사이트로 떠난다. 연결을 닫아 두어야 브라우저가 화면을 기억했다가 뒤로 가기에 바로 되살린다 */
function leave() {
  clearTimeout(retry);
  const old = socket;
  socket = null; // 닫혔다는 소식을 듣고 다시 잇지 않게 한다
  old?.close();
}

/** 기억해 둔 화면이 되살아났다. 떠나 있던 동안의 것은 이어지면 다시 읽는다 */
function comeBack(e: PageTransitionEvent) {
  if (!e.persisted || socket) return;
  setState('lost');
  connect();
}

/** 서버의 말을 마지막으로 들은 때(이 컴퓨터의 시각, 밀리초) */
export const lastHeard = () => heardAt;

/** 채널을 듣는다. 돌려준 함수를 부르면 그만 듣는다. */
export function listen<K extends keyof Channels & string>(channel: K, handler: (data: Channels[K]) => void): () => void {
  if (!socket && !everOpened && tries === 0) {
    connect();
    setInterval(renewIfSilent, 1_000);
    window.addEventListener('pagehide', leave);
    window.addEventListener('pageshow', comeBack);
  }
  let set = handlers.get(channel);
  if (!set) {
    handlers.set(channel, (set = new Set()));
    send('sub', [channel]);
  }
  set.add(handler as Handler);
  return () => {
    set.delete(handler as Handler);
    // 화면이 바뀌며 바로 다시 듣는 일이 잦아서 조금 기다렸다가 끊는다
    setTimeout(() => {
      if (set.size === 0 && handlers.get(channel) === set) {
        handlers.delete(channel);
        send('unsub', [channel]);
      }
    }, 1_000);
  };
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

export function useLiveState(): LiveState {
  return useSyncExternalStore(
    (f) => {
      stateListeners.add(f);
      return () => void stateListeners.delete(f);
    },
    () => state,
  );
}
