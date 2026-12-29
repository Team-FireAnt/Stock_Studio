import type { Timeframe } from '../../api/types';
import { TF_LABEL, type ChartKind } from '../../chart';
import { FIRST_FRAME } from '../../parts/timeframe';
import { createSavedStore } from '../../state/store';

/** 종목 화면의 차트를 어떤 모양으로 보는지. 다른 종목으로 가거나 다음에 와도 그대로다 */
export interface Look {
  tf: Timeframe;
  kind: ChartKind;
  /** 코스피나 코스닥의 등락률을 함께 그릴지 */
  compare: boolean;
}

export const KIND_LABEL: Record<ChartKind, string> = { candle: '캔들', line: '선', area: '영역' };

const isLook = (v: unknown): v is Look => {
  const { tf, kind, compare } = (v ?? {}) as Partial<Look>;
  return typeof tf === 'string' && tf in TF_LABEL && typeof kind === 'string' && kind in KIND_LABEL
    && typeof compare === 'boolean';
};

const FIRST: Look = { tf: FIRST_FRAME, kind: 'candle', compare: false };
export const look = createSavedStore<Look>('stock-studio.stock-chart', FIRST, isLook);
