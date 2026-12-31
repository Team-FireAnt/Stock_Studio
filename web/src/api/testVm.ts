// @ts-ignore 화면 코드에는 node 의 타입을 넣지 않는다
import { readFileSync } from 'node:fs';
import { createAlchemy } from '../../../alchemy/browser/alchemy.js';
import type { TeamCompile } from './strategyRequests';
import type { TeamResult } from './strategyResult';
import type { VmRunRequest } from './vm';

/**
 * 테스트에서만 쓴다. 테스트에는 Web Worker 가 없어서, 같은 VM 파일(alchemy.wasm)을 그 자리에서 바로 돌린다.
 * 쓰는 법: vi.mock('./vm', () => import('./testVm'));
 */
const vm = createAlchemy(readFileSync(new URL('../../../alchemy/browser/alchemy.wasm', import.meta.url)) as BufferSource);

/** 마지막으로 VM 에 넣은 값. 무엇을 넣었는지 시험에서 본다 */
export const ran: VmRunRequest[] = [];

export const vmCheck = async (source: string): Promise<TeamCompile> => (await vm).check(source);
export async function vmRun(request: VmRunRequest): Promise<TeamResult> {
  ran.push(request);
  return (await vm).run<TeamResult>(request);
}
