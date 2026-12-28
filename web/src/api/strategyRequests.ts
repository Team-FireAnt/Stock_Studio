import type { TeamError } from './strategyResult';

/**
 * 전략을 쓰고, 검사하고, 실행해 달라는 요청의 모양(#89). 화면 팀이 낸 요청안이고 아직 다른 팀이 답하지 않았다.
 * 받는 곳이 정해지지 않아 모양만 적어 두었다. 답이 오면 맞춰 고친다.
 */

/** 한국어로 쓴 요청을 코드로 */
export interface TeamWriteRequest {
  /** 사용자가 방금 쓴 문장, 또는 고른 보기 */
  message: string;
  /** 지금 편집기에 있는 코드. 없으면 빈 문자열 */
  source: string;
  /** 이 대화에서 앞서 주고받은 말. 처음이면 빈 목록 */
  history: { role: 'user' | 'ai'; text: string }[];
}
export interface TeamWriteReply {
  /** 컴파일러를 통과한 코드. 만들지 못했으면 null */
  source: string | null;
  /** 대화창에 보여 줄 말 */
  reply: string;
  /** 빠진 규칙을 되묻는 질문. options 는 눌러서 답할 보기다 */
  questions: { text: string; options: string[] }[];
}

/** 코드를 검사한 결과 */
export interface TeamCompile {
  ok: boolean;
  codes: string[];
  interval: string | null;
  errors: TeamError[];
}

/** 코드를 지난 며칠에 돌려 달라는 요청. 답은 TeamResult 다 */
export interface TeamRunRequest {
  source: string;
  code: string;
  /** "2026-12-22" */
  from: string;
  to: string;
  cash: number;
}
