import type { TeamInterval } from './candles';
import { ApiError, unlinked } from './client';
import { marketPost } from './market';
import type { Watch } from './market';
import type { TeamError, TeamResult } from './strategyResult';
import { vmCheck, vmRun } from './vm';
import { periodCandles } from './vmCandles';

/**
 * 전략을 쓰고, 검사하고, 실행해 달라는 요청의 모양(#89).
 * 검사와 미리 보기는 브라우저 안의 VM 이 한다(#139). 백테스트와 디버거, 공급사나 고객사를 쓰는 전략은 시세 서버가 돌린다.
 * 한국어를 코드로 바꾸는 요청은 받을 곳이 정해지지 않아 모양만 적어 두었다.
 */

/** 한국어로 쓴 요청을 코드로 */
export interface TeamWriteRequest {
  /** 사용자가 방금 쓴 문장, 또는 고른 보기 */
  message: string;
  /** 지금 편집기에 있는 코드. 없으면 빈 문자열 */
  source: string;
  /** 이 대화에서 앞서 주고받은 말. 처음이면 빈 목록 */
  history: { role: 'user' | 'ai'; text: string }[];
}
export interface TeamWriteReply {
  /** 컴파일러를 통과한 코드. 만들지 못했으면 null */
  source: string | null;
  /** 대화창에 보여 줄 말 */
  reply: string;
  /** 빠진 규칙을 되묻는 질문. options 는 눌러서 답할 보기다 */
  questions: { text: string; options: string[] }[];
}

/** 코드를 검사한 결과. 코드에는 종목이 적혀 있지 않아서 종목은 오지 않는다 */
export interface TeamCompile {
  ok: boolean;
  /** 봉 하나의 길이. 1분봉이면 "1m" */
  interval: string | null;
  /** 틀린 부분이 끝나는 자리(end_line, end_column)는 오지 않는다. 그 줄의 끝까지 표시한다 */
  errors: TeamError[];
}

/**
 * 코드를 지난 며칠에 돌려 달라는 요청. 며칠을 돌려도 답은 합쳐서 온다.
 * 종목은 20개까지, 2026-12-28 부터의 날에 한해 종목 수 × 평일 수는 60까지 받는다. 여러 종목이 한 계좌의 돈(cash)을 함께 쓴다(#89).
 */
export interface TeamRunRequest {
  source: string;
  /** 사고파는 종목 모두. 코드에 적혀 있지 않아서 화면이 골라 보낸다 */
  codes: string[];
  /** 기준 종목. 코드의 leader 가 가리키는 회사다. 기준 종목을 쓰지 않는 전략이면 null */
  leader: string | null;
  /** "2026-12-22" */
  from: string;
  to: string;
  /** 처음에 가진 돈(원) */
  cash: number;
  /** 사용자가 적은 수수료(%). 사고팔 때 각각 낸다 */
  fee_pct: number;
  /** 사용자가 적은 세금(%). 팔 때만 낸다 */
  tax_pct: number;
  /**
   * 적으면 그 종목의 봉마다 조건 값을 함께 받는다(#117). codes 에 있는 종목이어야 한다.
   * from 과 to 는 봉이 끝난 시각("2026-12-24T10:00:00+09:00")이고 둘 다 포함한다. 디버거는 기간 전체를 묻는다. 석 달이면 답이 11MB 쯤 된다
   */
  trace?: { code: string; from: string; to: string };
  /** false 면 plots, markers, hlines 가 빈 목록으로 온다(#136). 적지 않으면 모두 온다 */
  drawings?: boolean;
}

/** 서버에 그 주소가 없으면 받을 곳이 없는 것으로 본다 */
const orUnlinked = (e: unknown): never => {
  throw e instanceof ApiError && e.status === 404 ? unlinked() : e;
};

/** 실행하지 못했을 때의 답. 서버와 VM 이 실패했을 때 주는 것과 같은 모양이다 */
const failed = (message: string): TeamResult => ({
  ok: false, code: null, interval: null, return_pct: null, trade_count: null,
  plots: [], markers: [], hlines: [], signals: [], fills: [], unfilled: [], equity: [], trace: [],
  errors: [{ line: null, column: null, type: 'E_RUN', message }],
});

/** 돌릴 수 있는 봉의 길이(분)와 시세 서버가 부르는 이름 */
const INTERVALS: Record<string, TeamInterval> = { '1m': '1m', '5m': '5m', '15m': '15m', '30m': '30m', '60m': '1h' };

/**
 * 공급사나 고객사 목록을 쓰는 전략인지. 이런 전략은 기간 동안의 관계가 있어야 돌릴 수 있는데,
 * 그것을 한 번에 주는 주소가 아직 없어서 브라우저에서 돌리지 못한다(#139). 서버와 같은 방법으로 알아본다.
 */
export const usesRelations = (source: string) => source.includes('.suppliers') || source.includes('.customers');

/** 코드가 맞는지 브라우저의 VM 으로 본다 */
export function checkStrategy(source: string, signal?: AbortSignal): Promise<TeamCompile> {
  if (signal?.aborted) return Promise.reject(signal.reason as Error);
  return vmCheck(source).then((checked) => {
    if (signal?.aborted) throw signal.reason;
    return checked;
  });
}

/**
 * 시세 서버에서 돌린다(#89). 백테스트와 디버거, 공급사나 고객사를 쓰는 전략이 쓴다.
 * 서버는 저장된 봉을 바로 읽으므로 긴 기간도 브라우저가 봉을 읽어 오는 것보다 빠르다. 한 번에 하나만 돌려서 앞의 것이 끝날 때까지 기다린다.
 */
export const runOnServer = (request: TeamRunRequest, signal?: AbortSignal, watch?: Watch): Promise<TeamResult> =>
  marketPost<TeamResult>('/strategy/run', request, signal, watch).catch(orUnlinked);

/**
 * 코드를 지난 며칠에 돌린다. 그 기간의 봉을 시세 서버의 /candles 로 읽어 브라우저의 VM 에 넣는다.
 * 봉의 길이는 코드에 적힌 것(on candle(5m))을 따른다. 답의 모양은 서버가 돌릴 때와 같다(#72).
 */
export async function runStrategy(request: TeamRunRequest, signal?: AbortSignal): Promise<TeamResult> {
  if (usesRelations(request.source)) return runOnServer(request, signal);
  const { from, to, ...rest } = request;
  const checked = await checkStrategy(request.source, signal);
  // 틀린 코드는 봉을 읽지 않고 VM 에 그대로 넣어, 실패했을 때의 답을 VM 이 만들게 한다
  if (!checked.ok) return vmRun({ ...rest, candles: [] }, signal);
  const interval = INTERVALS[checked.interval ?? ''];
  if (!interval) return failed(`${checked.interval ?? '이 길이의 봉'}은 돌릴 수 없어요. 1m, 5m, 15m, 30m, 60m 가운데 하나로 적어 주세요.`);
  const candles = await periodCandles([...request.codes, ...(request.leader ? [request.leader] : [])], interval, from, to, signal);
  return vmRun({ ...rest, candles }, signal);
}
