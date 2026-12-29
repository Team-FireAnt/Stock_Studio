import { fetchCandles, type TeamCandle, type TeamInterval } from './candles';
import { epochOf } from './market';
import { serverNow } from '../state/clock';

/** 서버가 한 번에 주는 봉의 수. 요청 하나에 0.5초쯤 걸려서 가장 크게 묻는다 */
const MOST = 1_000;
const DAY = 86_400;
/** 기억해 두는 묶음의 수. 종목 하나의 한 기간이 한 묶음이다 */
const KEEP = 40;

const dayStart = (day: string) => epochOf(`${day}T00:00:00+09:00`);

/** 한 종목의 [first, last) 에 시작한 봉. 끝에서부터 거꾸로 1,000개씩 이어 읽는다 */
async function read(code: string, interval: TeamInterval, first: number, last: number, signal?: AbortSignal): Promise<TeamCandle[]> {
  const pages: TeamCandle[][] = [];
  let before = last;
  while (before > first) {
    const { candles, more } = await fetchCandles({ code, interval, before, count: MOST }, signal);
    const oldest = candles[0];
    if (!oldest) break;
    pages.unshift(candles);
    const next = epochOf(oldest.time);
    if (!more || next >= before) break;
    before = next;
  }
  return pages.flat().filter((c) => epochOf(c.time) >= first);
}

/** 이미 지난 기간의 봉은 바뀌지 않으므로 기억해 둔다. 같은 백테스트를 디버거로 다시 돌릴 때 다시 읽지 않는다 */
const kept = new Map<string, Promise<TeamCandle[]>>();

/** 기억해 둔 봉을 잊는다 */
export const forgetCandles = () => kept.clear();

function candlesOf(code: string, interval: TeamInterval, first: number, last: number, signal?: AbortSignal): Promise<TeamCandle[]> {
  if (last > serverNow()) return read(code, interval, first, last, signal);
  const key = [code, interval, first, last].join(' ');
  let answer = kept.get(key);
  if (!answer) {
    // 여럿이 함께 기다릴 수 있어서, 한 곳이 그만둬도 읽기는 끝까지 한다
    answer = read(code, interval, first, last);
    answer.catch(() => kept.delete(key));
    kept.set(key, answer);
    for (const old of kept.keys()) {
      if (kept.size <= KEEP) break;
      kept.delete(old);
    }
  }
  return answer;
}

/**
 * 브라우저의 VM 에 넣을 봉(#139). 사고팔 종목과 기준 종목의 from 부터 to 까지(둘 다 포함, "2026-12-24")의 끝난 봉을
 * 시세 서버의 /candles 로 읽어 합친다. 장 시작 전과 장 마감 뒤의 봉도 들어 있다. 서버가 전략을 돌릴 때 넣는 봉과 같은 구간이다.
 */
export async function periodCandles(codes: readonly string[], interval: TeamInterval, from: string, to: string, signal?: AbortSignal): Promise<TeamCandle[]> {
  const [first, last] = [dayStart(from), dayStart(to) + DAY];
  const found = await Promise.all([...new Set(codes)].map((code) => candlesOf(code, interval, first, last, signal)));
  const now = serverNow();
  // 아직 만들어지는 봉은 넣지 않는다. VM 은 끝난 봉만 받는다
  return found.flat().filter((c) => epochOf(c.bar_close_time) <= now);
}
