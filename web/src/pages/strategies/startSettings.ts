import type { TeamLiveRequest } from '../../api/liveStrategy';
import { createSavedStore } from '../../state/store';
import { CASH, FEE, MOST_STOCKS, TAX } from '../backtests/settings';

/** 켤 때 적는 것. 백테스트의 설정에서 기간만 뺀 것이다. 빈칸은 null */
export interface StartSettings {
  /** 사고팔 종목. 코드에는 종목이 적혀 있지 않아서 여기서 고른다 */
  symbols: string[];
  /** 코드의 leader 가 가리키는 기준 종목 */
  leader: string | null;
  cash: number | null;
  /** 퍼센트. 0.015 는 0.015% */
  fee: number | null;
  tax: number | null;
}

export const USUAL: StartSettings = { symbols: [], leader: null, cash: 10_000_000, fee: 0.015, tax: 0.2 };

export type StartTrouble = Partial<Record<keyof StartSettings, string>>;

/** 칸마다의 문제. 비어 있으면 켤 수 있다. needsLeader 는 코드가 기준 종목(leader)을 쓰는지다 */
export function startTroubleOf(s: StartSettings, needsLeader: boolean): StartTrouble {
  const out: StartTrouble = {};
  if (s.symbols.length === 0) out.symbols = '종목을 골라 주세요.';
  else if (s.symbols.length > MOST_STOCKS) out.symbols = `종목은 ${MOST_STOCKS}개까지 고를 수 있어요.`;
  if (needsLeader && !s.leader) out.leader = '기준 종목을 골라 주세요.';
  if (s.cash === null || s.cash < CASH.min || s.cash > CASH.max) out.cash = '10만 원부터 100억 원까지 적을 수 있어요.';
  if (s.fee === null || s.fee < FEE.min || s.fee > FEE.max) out.fee = '0%부터 1%까지 적을 수 있어요.';
  if (s.tax === null || s.tax < TAX.min || s.tax > TAX.max) out.tax = '0%부터 1%까지 적을 수 있어요.';
  return out;
}

/** 문제가 없는 설정을 서버에 보낼 모양으로 바꾼다. 돈은 원 단위 정수로 보낸다 */
export const startRequestOf = (s: StartSettings, source: string, needsLeader: boolean): TeamLiveRequest => ({
  source, codes: s.symbols, leader: needsLeader ? s.leader : null, cash: Math.floor(s.cash!), fee_pct: s.fee!, tax_pct: s.tax!,
});

const isText = (v: unknown): v is string => typeof v === 'string';
const isAmount = (v: unknown): v is number | null => v === null || typeof v === 'number';
const isSettings = (v: Partial<StartSettings> | null) =>
  Array.isArray(v?.symbols) && v.symbols.every(isText) && (v.leader === null || isText(v.leader)) && isAmount(v.cash) && isAmount(v.fee) && isAmount(v.tax);
const isSaved = (v: unknown): v is Record<string, StartSettings> =>
  typeof v === 'object' && v !== null && !Array.isArray(v) && Object.values(v).every(isSettings);

/** 전략마다 마지막으로 켤 때 적은 것. 다시 켤 때 채워 둔다 */
export const startSettings = createSavedStore<Record<string, StartSettings>>('stock-studio.live.settings', {}, isSaved);
