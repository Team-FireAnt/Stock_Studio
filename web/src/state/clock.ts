import type { Epoch } from '../api/types';

let ahead = 0; // 서버 시각 - 이 컴퓨터 시각(초)

/**
 * 서버의 시각(epoch 초). 시세와 견줄 때는 Date.now() 대신 언제나 이것을 쓴다.
 * 이 컴퓨터의 시계가 틀렸거나 시계를 지난 날로 돌려 켰으면(Demo 브랜치의 demo/run.sh live) 둘이 다르다.
 */
export const serverNow = (): Epoch => Date.now() / 1_000 + ahead;

/** 최근에 받은 몇 번의 차이. 서버는 5초마다 알려 준다 */
const gaps: number[] = [];
const KEEP = 3;

/**
 * 서버가 알려 준 시각에 맞춘다. 늦게 도착한 시각은 언제나 이르게 보인다. 처음 이을 때 서버가 몇 초 전에 보낸 값을 다시 주기도 한다.
 * 그래서 최근 몇 번 가운데 가장 앞선 것을 믿는다. 한 번 늦었다고 시계가 뒤로 가지 않고, 정말 달라졌으면 곧 따라간다.
 */
export function syncClock(server: Epoch) {
  gaps.push(server - Date.now() / 1_000);
  if (gaps.length > KEEP) gaps.shift();
  const gap = Math.max(...gaps);
  // 서버 시각은 초 단위라 1초쯤은 늘 흔들린다. 그보다 크게 다를 때만 맞춘다
  if (Math.abs(gap - ahead) > 1.5) ahead = gap;
}
