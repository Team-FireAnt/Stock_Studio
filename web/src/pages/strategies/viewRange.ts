import { joinSync, type SharedRange } from '../../chart/sync';

/** 이름이 같은 차트끼리 십자선과 보는 구간을 함께 움직인다 */
export const SYNC = 'strategy';

/**
 * 전략의 차트들이 함께 보는 구간. 차트에는 구간을 정해 주는 속성이 없어서, 차트끼리 구간을 맞추는 묶음에 들어가
 * 다른 차트인 것처럼 알려 준다. 사용자가 끌어서 옮긴 구간도 기억했다가 차트의 크기가 바뀌면 다시 맞춘다.
 */
export class ViewRange {
  private link: ReturnType<typeof joinSync> | null = null;
  private pick: ((width: number) => SharedRange) | null = null;

  /** 돌려주는 함수를 부르면 묶음에서 나간다 */
  join(): () => void {
    const link = joinSync(SYNC, this);
    this.link = link;
    return link.leave;
  }

  /** pick 은 차트의 너비에 맞는 구간을 고른다. null 이면 차트가 처음 정한 구간(마지막 봉)에 둔다 */
  show(pick: ((width: number) => SharedRange) | null, width: number) {
    this.pick = pick;
    this.fit(width);
  }
  /** 차트의 너비가 정해지거나 바뀌었다 */
  fit(width: number) {
    if (this.pick) this.link?.group.range(this, this.pick(width));
  }

  onRange(range: SharedRange) {
    this.pick = () => range;
  }
  onCrosshair() {}
  onAxis() {}
}
