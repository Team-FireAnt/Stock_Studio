/**
 * 공급 관계(#88 의 5번). 화면 팀이 낸 요청안이고 지식 그래프 쪽이 아직 답하지 않았다.
 * 받는 곳이 정해지지 않아 모양만 적어 두었다.
 */

/** 한 회사와 이어진 회사들 */
export interface TeamGraph {
  center: string;
  nodes: { code: string; name: string }[];
  edges: {
    /** from 이 to 에 납품한다 */
    from: string;
    to: string;
    kind: 'supplies';
    label: string;
    /** 출처와 그 원문 */
    source: string;
    link: string;
    /** 이 관계가 알려진 날. "2026-03-02" */
    since: string;
  }[];
}
