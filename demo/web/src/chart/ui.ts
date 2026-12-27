import { useSyncExternalStore } from 'react';
import type { DealBox } from './paintNotes';
import type { Anchor, Point, Tool } from './shapes';

/** 캔버스가 화면의 다른 부분(범례, 버튼, 도구 막대)에 알려 주는 것 */
export interface ChartUi {
  tool: Tool;
  /** 십자선이 놓인 봉. 없으면 null */
  index: number | null;
  /** 키보드로 옮긴 봉을 읽어 줄 글. 값이 실시간으로 바뀔 때마다 다시 읽지 않게, 옮긴 순간의 글을 둔다 */
  spoken: string;
  /** 마지막 봉(멈춰 있는 차트에서는 멈춘 봉)이 화면 밖에 있으면 어느 쪽인지 */
  away: 'left' | 'right' | null;
  /** 사용자가 가격 축을 끌어서 바꿔 놓았다 */
  scaled: boolean;
  /** 차트가 낮거나 좁아서 범례를 다 펴면 봉을 가린다 */
  small: boolean;
  /** 칸마다 위쪽의 y */
  tops: readonly number[];
  /** 봉을 그리는 곳의 왼쪽 끝과, 그 오른쪽과 아래에 있는 축의 크기 */
  left: number;
  axisW: number;
  axisH: number;
  /** 포인터가 올라온 주문 표시 */
  deal: DealBox | null;
  /** 글자를 넣고 있는 자리 */
  typing: { at: Anchor; point: Point } | null;
}

/** 포인터가 움직일 때마다 차트 전체를 다시 그리지 않도록, 화면의 조각들이 필요한 값만 골라 듣는다. */
export class UiStore {
  private state: ChartUi = {
    tool: 'cursor', index: null, spoken: '', away: null, scaled: false, small: false, tops: [0], left: 0, axisW: 0, axisH: 0, deal: null, typing: null,
  };
  private readonly listeners = new Set<() => void>();

  readonly get = () => this.state;
  readonly subscribe = (f: () => void) => {
    this.listeners.add(f);
    return () => void this.listeners.delete(f);
  };

  set(patch: Partial<ChartUi>) {
    const keys = Object.keys(patch) as (keyof ChartUi)[];
    if (keys.every((k) => Object.is(this.state[k], patch[k]))) return;
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((f) => f());
  }
}

export const useUi = <K extends keyof ChartUi>(ui: UiStore, key: K): ChartUi[K] => useSyncExternalStore(ui.subscribe, () => ui.get()[key]);
