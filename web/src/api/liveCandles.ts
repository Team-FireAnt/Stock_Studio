import type { TeamCandle } from './candles';
import type { TeamBook } from './orderbook';

/**
 * 장중 봉(#73). WebSocket /live 에 붙어 볼 종목을 보내면 아래를 받는다. 종목은 20개까지다.
 * 코드와 시작 시각이 같은 봉이 또 오면 붙이지 않고 바꿔 그린다.
 */

/** 화면이 보내는 말. 보는 종목을 바꿀 때도 같은 말을 다시 보낸다 */
export interface LiveWatch {
  type: 'watch';
  codes: string[];
}

export type LiveMessage =
  /** watch 의 답. 오늘 이미 끝난 봉 전부다. 받으면 차트를 비우고 다시 그린다 */
  | { type: 'history'; candles: TeamCandle[] }
  /** 아직 끝나지 않은 봉 하나와 가장 최근 호가. 바뀐 것이 없어도 종목마다 1초에 한 번 온다. 오늘 받은 호가가 없으면 book 이 null 이다 */
  | { type: 'forming'; candle: TeamCandle; book: TeamBook | null }
  /** 방금 끝난 봉이나 고쳐진 봉 하나 */
  | { type: 'candle'; candle: TeamCandle }
  | { type: 'error'; message: string };

/** forming 이 이만큼(초) 안 오면 연결에 문제가 생긴 것이다. 다만 오늘 체결이 한 번도 없던 종목은 처음부터 오지 않는다 */
export const SILENT_S = 5;

type Heard = (message: LiveMessage) => void;

/** 한 연결로 볼 수 있는 종목 수 */
export const MOST_CODES = 20;
const RETRY_MS = 3_000;

const watchers = new Map<string, Set<Heard>>();
let socket: WebSocket | null = null;
let retry: ReturnType<typeof setTimeout> | undefined;

/**
 * 받은 말을 종목별로 나눈다. history 는 보는 종목들의 봉이 한 묶음에 섞여 오기도 해서, 종목마다 그 종목의 봉만 담아 따로 넘긴다.
 * error 는 어느 종목의 것인지 알 수 없어 종목이 undefined 다.
 */
export function byCode(message: LiveMessage): [code: string | undefined, message: LiveMessage][] {
  if (message.type === 'error') return [[undefined, message]];
  if (message.type !== 'history') return [[message.candle.code, message]];
  const sorted = new Map<string, TeamCandle[]>();
  for (const candle of message.candles) sorted.set(candle.code, [...(sorted.get(candle.code) ?? []), candle]);
  return [...sorted].map(([code, candles]) => [code, { type: 'history', candles }]);
}

function tell() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'watch', codes: [...watchers.keys()].slice(0, MOST_CODES) } satisfies LiveWatch));
}

function connect() {
  if (socket || !watchers.size || typeof WebSocket === 'undefined') return;
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/market/live`);
  socket = ws;
  ws.onopen = tell;
  ws.onmessage = (event) => {
    let message: LiveMessage;
    try {
      message = JSON.parse(String(event.data)) as LiveMessage;
    } catch {
      return;
    }
    for (const [code, part] of byCode(message)) {
      // error 는 어느 종목의 것인지 알 수 없어 모두에게 알린다
      (code === undefined ? [...watchers.values()] : [watchers.get(code) ?? new Set<Heard>()]).forEach((set) => set.forEach((f) => f(part)));
    }
  };
  ws.onclose = () => {
    if (socket === ws) socket = null;
    clearTimeout(retry);
    if (watchers.size) retry = setTimeout(connect, RETRY_MS);
  };
}

/**
 * 종목 하나의 장중 봉과 호가를 듣는다. 듣는 곳이 있는 동안만 연결하고, 끊기면 3초 뒤 다시 잇는다.
 * 다시 이어지면 서버가 history 를 새로 보내므로 빠진 봉이 채워진다. 돌려준 함수를 부르면 그만 듣는다.
 */
export function watchLive(code: string, heard: Heard): () => void {
  const set = watchers.get(code) ?? new Set<Heard>();
  watchers.set(code, set.add(heard));
  if (set.size === 1) tell();
  connect();
  return () => {
    set.delete(heard);
    if (set.size) return;
    watchers.delete(code);
    if (watchers.size) return tell();
    clearTimeout(retry);
    socket?.close();
    socket = null;
  };
}
