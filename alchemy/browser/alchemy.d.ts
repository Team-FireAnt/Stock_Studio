/** 시세 서버의 `/candles`가 주는 봉. 다른 칸이 더 있어도 된다 */
export interface Candle {
  code: string;
  time: string;
  bar_close_time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  traded_value: number;
  prev_close: number | null;
}

/** `known_at`(Unix 초)부터 다음 줄 전까지의 관계. `[]`는 없음, `null`은 모름이다 */
export interface Relation {
  known_at: number;
  suppliers?: string[] | null;
  customers?: string[] | null;
}

/** `/strategy/run`에 보내던 값에 `candles`와 `relations`를 더한 것 */
export interface RunRequest {
  source: string;
  codes: string[];
  leader?: string | null;
  cash: number;
  fee_pct?: number;
  tax_pct?: number;
  trace?: { code: string; from: string; to: string } | null;
  /** `false`면 `plots`, `markers`, `hlines`가 빈 목록으로 온다. 적지 않으면 모두 온다 */
  drawings?: boolean;
  /** 사고팔 종목과 기준 종목의 끝난 봉. 순서는 상관없다 */
  candles: Candle[];
  /** 공급사나 고객사를 쓰는 전략에는 꼭 있어야 한다 */
  relations?: Relation[] | null;
}

export interface CheckResult {
  ok: boolean;
  interval: string | null;
  errors: { line: number | null; column: number | null; type: string; message: string }[];
}

export interface Alchemy {
  check(source: string): Promise<CheckResult>;
  /** 답의 모양은 이슈 #72와 같다. `T`에 화면이 이미 쓰는 결과 타입을 넣는다 */
  run<T = unknown>(request: RunRequest): Promise<T>;
}

export function loadAlchemy(address: string | URL): Promise<Alchemy>;
export function createAlchemy(bytes: BufferSource): Promise<Alchemy>;
