import { isoKst, marketGet } from './market';
import type { Epoch } from './types';

/** 공급 관계(#88 의 5번). 지식 그래프가 찾은 것을 시세 서버가 /relations 로 전해 준다 */

/** 한 회사와 이어진 회사들 */
export interface TeamGraph {
  center: string;
  /** 가운데 회사가 맨 앞이다. 회사 목록에 없는 종목은 빠진다 */
  nodes: { code: string; name: string }[];
  /** 찾아봤는데 없으면 [], 모르는 종목이거나 데이터가 시작되기 전이면 null. 회사 한 쌍에 선은 하나다 */
  edges: {
    /** from 이 to 에 납품한다 */
    from: string;
    to: string;
    kind: 'supplies';
    label: string;
    /** 출처와 그 원문 */
    source: string;
    link: string;
  }[] | null;
}

/** at 에 이미 알려져 있고 계약이 끝나지 않은 관계. at 을 빼면 지금이다 */
export const fetchRelations = (code: string, at?: Epoch, signal?: AbortSignal): Promise<TeamGraph> =>
  marketGet<TeamGraph>('/relations', { code, at: at === undefined ? undefined : isoKst(at) }, signal);
