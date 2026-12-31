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
    /** 처음 알려진 날. "2026-05-22" */
    since?: string;
  }[] | null;
  /**
   * 그때 살아 있는 계약 전부(#88). 선은 회사 한 쌍에 하나지만 여기는 계약마다 하나다. 나중에 알려진 것이 앞이다.
   * 살아 있는 계약이 없으면 [], 관계를 모르는 회사면 null 이고, 이 칸을 모르는 서버는 주지 않는다
   */
  contracts?: TeamContract[] | null;
  /** 공시에 적힌 말로 계약을 묶은 것. 관계를 모르는 회사면 null 이고, 이 칸을 모르는 서버는 주지 않는다 */
  keywords?: TeamKeyword[] | null;
  /** 하루 등락률이 비슷했는지 잰 것. 쓸 점수가 없으면 null 이다 */
  co_movement?: TeamCoMovement | null;
}

/** 키워드 하나와 거기에 든 계약들. 계약이 많은 키워드가 앞이고, 한 계약이 여러 키워드에 들 수 있다 */
export interface TeamKeyword {
  name: string;
  contracts: TeamContract[];
}

/** 계약 하나와 그 공시 */
export interface TeamContract {
  from: string;
  to: string;
  /** 무엇을 파는 계약인지. 공시에 적혀 있지 않으면 null */
  content: string | null;
  /** 정정까지 반영한 마지막 공시 */
  link: string;
  /** 그 계약이 처음 알려진 날. 정정된 계약이면 link 의 공시 날짜와 다를 수 있다 */
  since: string;
}

export interface TeamCoMovement {
  /** 이 점수를 쓰기 시작한 날. 그 전날까지의 주가로 계산했다 */
  started_on: string;
  /** 계산에 쓴 거래일 수 */
  window_days: number;
  /** 화면에 처음 보여 줄 기준. 점수가 이보다 낮아도 답에는 있다 */
  threshold: number;
  /** 여기에 없는 짝은 아직 점수가 없는 것이다 */
  pairs: TeamPair[];
}

/** 회사 한 쌍이 함께 움직인 기록. from, to 는 공급 선과 같은 순서이고 방향의 뜻은 없다 */
export interface TeamPair {
  from: string;
  to: string;
  /** -1~1. 클수록 하루 등락률이 비슷했다. null 은 모르는 것이다 */
  score: number | null;
  /** 가운데 회사가 3% 이상 오른 날 가운데 상대 회사도 시장 평균보다 더 오른 날. 모르면 null, 그런 날이 없으면 [] */
  hit_days: string[] | null;
  /** 그 가운데 상대 회사는 그러지 못한 날 */
  miss_days: string[] | null;
}

/** at 에 이미 알려져 있고 계약이 끝나지 않은 관계. at 을 빼면 지금이다 */
export const fetchRelations = (code: string, at?: Epoch, signal?: AbortSignal): Promise<TeamGraph> =>
  marketGet<TeamGraph>('/relations', { code, at: at === undefined ? undefined : isoKst(at) }, signal);
