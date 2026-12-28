import { ApiError, unlinked } from './client';
import { marketPost } from './market';
import type { TeamError, TeamResult } from './strategyResult';

/**
 * 전략을 쓰고, 검사하고, 실행해 달라는 요청의 모양(#89).
 * 검사와 실행은 시세 서버가 받기로 했다. 서버가 그 주소를 아직 만들지 않았으면 "아직 연결되지 않았어요"로 끝난다.
 * 한국어를 코드로 바꾸는 요청은 받을 곳이 정해지지 않아 모양만 적어 두었다.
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

/** 코드를 검사한 결과. 코드에는 종목이 적혀 있지 않아서 종목은 오지 않는다 */
export interface TeamCompile {
  ok: boolean;
  /** 봉 하나의 길이. 1분봉이면 "1m" */
  interval: string | null;
  /** 틀린 부분이 끝나는 자리(end_line, end_column)는 오지 않는다. 그 줄의 끝까지 표시한다 */
  errors: TeamError[];
}

/**
 * 코드를 지난 며칠에 돌려 달라는 요청. 며칠을 돌려도 답은 합쳐서 온다.
 * codes, cash, fee_pct, tax_pct 는 화면 팀이 다시 요청한 모양이고 아직 다른 팀이 답하지 않았다(#89). 앞서 맞춘 모양은 종목 하나(code)이고 cash 는 쓰지 않는다.
 * 종목을 여럿 보냈을 때 답이 어떤 모양으로 오는지도 정해지지 않았다.
 */
export interface TeamRunRequest {
  source: string;
  /** 사고파는 종목 모두. 코드에 적혀 있지 않아서 화면이 골라 보낸다 */
  codes: string[];
  /** 기준 종목. 코드의 leader 가 가리키는 회사다. 기준 종목을 쓰지 않는 전략이면 null */
  leader: string | null;
  /** "2026-12-22" */
  from: string;
  to: string;
  /** 처음에 가진 돈(원) */
  cash: number;
  /** 사용자가 적은 수수료(%). 사고팔 때 각각 낸다 */
  fee_pct: number;
  /** 사용자가 적은 세금(%). 팔 때만 낸다 */
  tax_pct: number;
}

/** 서버가 그 주소를 아직 만들지 않았으면 받을 곳이 없는 것으로 본다 */
const orUnlinked = (e: unknown): never => {
  throw e instanceof ApiError && e.status === 404 ? unlinked() : e;
};

export const checkStrategy = (source: string, signal?: AbortSignal): Promise<TeamCompile> =>
  marketPost<TeamCompile>('/strategy/check', { source }, signal).catch(orUnlinked);

export const runStrategy = (request: TeamRunRequest, signal?: AbortSignal): Promise<TeamResult> =>
  marketPost<TeamResult>('/strategy/run', request, signal).catch(orUnlinked);
