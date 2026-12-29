import type { RunRequest } from '../../../alchemy/browser/alchemy.js';
import { ApiError } from './client';
import type { TeamCompile } from './strategyRequests';
import type { TeamResult } from './strategyResult';

/**
 * 브라우저 안의 Alchemy VM(#139). 코드 검사와 지난 봉 돌리기를 서버에 부탁하지 않고 여기서 한다.
 * VM 은 Web Worker(vmWorker.ts)에서 돈다. 답의 모양은 /strategy/check, /strategy/run 과 같다(#89, #72).
 */

/** VM 에 넣는 값. /strategy/run 에 보내던 값에서 from, to 를 빼고 봉(candles)을 더한 것이다 */
export type VmRunRequest = RunRequest;

/** 워커에 시키는 일과 그 답 */
export type VmJob =
  | { id: number; kind: 'check'; source: string }
  | { id: number; kind: 'run'; request: VmRunRequest }
  /** 봉마다 시가, 고가, 저가, 종가, 거래량, 거래대금을 차례로 적은 숫자들(prices)에 코드를 돌려, 코드가 그린 선만 받는다 */
  | { id: number; kind: 'lines'; source: string; prices: Float64Array };
export type VmAnswer = { id: number; result: unknown } | { id: number; error: string };

const FAILED = '브라우저에서 전략을 돌리지 못했어요.';
const hire = () => new Worker(new URL('./vmWorker.ts', import.meta.url), { type: 'module' });
const failure = (why: string) => new ApiError(`${FAILED} ${why}`.trim(), 0);

/** 일 하나를 맡기고 답을 기다린다. 워커가 답하기 전에 죽으면 실패다 */
function ask<T>(worker: Worker, job: VmJob): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const heard = ({ data }: MessageEvent<VmAnswer>) => {
      if (data.id !== job.id) return;
      off();
      if ('error' in data) reject(failure(data.error));
      else resolve(data.result as T);
    };
    const broke = (event: ErrorEvent) => {
      off();
      reject(failure(event.message ?? ''));
    };
    const off = () => {
      worker.removeEventListener('message', heard);
      worker.removeEventListener('error', broke);
    };
    worker.addEventListener('message', heard);
    worker.addEventListener('error', broke);
    worker.postMessage(job);
  });
}

let checker: Worker | null = null;
let jobs = 0;

/** 코드가 맞는지 본다. 검사는 금방 끝나서 워커 하나를 계속 쓴다 */
export function vmCheck(source: string): Promise<TeamCompile> {
  checker ??= hire();
  return ask<TeamCompile>(checker, { id: ++jobs, kind: 'check', source }).catch((e: unknown) => {
    checker?.terminate();
    checker = null;
    throw e;
  });
}

/**
 * 넣은 봉을 모두 돌린다. 오래 걸릴 수 있어 돌릴 때마다 워커를 새로 쓰고, 끝나거나 그만두면(signal) 곧바로 없앤다.
 * 그래서 그만둔 계산이 뒤에서 계속 돌지 않는다.
 */
export function vmRun(request: VmRunRequest, signal?: AbortSignal): Promise<TeamResult> {
  if (signal?.aborted) return Promise.reject(signal.reason as Error);
  const worker = hire();
  return new Promise<TeamResult>((resolve, reject) => {
    const stop = () => reject(signal!.reason as Error);
    signal?.addEventListener('abort', stop, { once: true });
    ask<TeamResult>(worker, { id: ++jobs, kind: 'run', request }).then(resolve, reject).finally(() => signal?.removeEventListener('abort', stop));
  }).finally(() => worker.terminate());
}

let drawer: Worker | null = null;

/**
 * 차트의 지표를 계산한다. 코드(source)를 봉에 돌려, plot 을 적은 순서대로 봉마다 값 하나씩인 선들을 받는다. 값없음은 NaN 이다.
 * 봉의 시각은 넣지 않는다. 지표는 봉의 순서만 보므로 틱이나 일봉에도 쓸 수 있다. 1초마다 부르므로 워커 하나를 계속 쓴다.
 */
export function vmLines(source: string, prices: Float64Array): Promise<Float64Array[]> {
  drawer ??= hire();
  const job: VmJob = { id: ++jobs, kind: 'lines', source, prices };
  return ask<Float64Array[]>(drawer, job).catch((e: unknown) => {
    drawer?.terminate();
    drawer = null;
    throw e;
  });
}

/** 이 브라우저에서 VM 을 돌릴 수 있는지. 테스트에는 Web Worker 가 없다 */
export const canRunVm = () => typeof Worker !== 'undefined';
