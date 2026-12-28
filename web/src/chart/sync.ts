import type { Epoch, Timeframe } from '../api/types';

/** 보고 있는 구간. 종목마다 봉의 수가 달라서 봉 번호가 아니라 시각으로 주고받는다. */
export interface SharedRange {
  tf: Timeframe;
  /** 오른쪽 끝에 있는 봉의 시각 */
  t: Epoch;
  /** 그 봉에서 오른쪽으로 더 나간 봉 수(소수) */
  extra: number;
  /** 화면에 들어가는 봉 수 */
  count: number;
}

/** 십자선이 놓인 봉의 시작과 끝 */
export type Span = readonly [start: Epoch, end: Epoch];

interface Member {
  onCrosshair(span: Span | null): void;
  onRange(range: SharedRange): void;
  onAxis(width: number): void;
}

/** 이름이 같은 차트끼리 십자선의 시각, 보는 구간, 가격 축의 너비를 맞춘다. 축의 너비가 같아야 위아래로 놓은 차트의 같은 시각이 한 줄에 온다. */
class SyncGroup {
  private readonly axis = new Map<Member, number>();

  join(member: Member) {
    this.axis.set(member, 0);
  }

  leave(member: Member) {
    this.axis.delete(member);
    this.shareAxis();
  }

  crosshair(from: Member, span: Span | null) {
    for (const m of this.axis.keys()) if (m !== from) m.onCrosshair(span);
  }

  range(from: Member, range: SharedRange) {
    for (const m of this.axis.keys()) if (m !== from) m.onRange(range);
  }

  axisWidth(from: Member, width: number) {
    if (this.axis.get(from) === width) return;
    this.axis.set(from, width);
    this.shareAxis();
  }

  private shareAxis() {
    const widest = Math.max(0, ...this.axis.values());
    for (const m of this.axis.keys()) m.onAxis(widest);
  }

  get empty() {
    return this.axis.size === 0;
  }
}

const groups = new Map<string, SyncGroup>();

export type { SyncGroup, Member as SyncMember };

export function joinSync(name: string, member: Member): { group: SyncGroup; leave: () => void } {
  let group = groups.get(name);
  if (!group) groups.set(name, (group = new SyncGroup()));
  group.join(member);
  return {
    group,
    leave: () => {
      group.leave(member);
      if (group.empty && groups.get(name) === group) groups.delete(name);
    },
  };
}
