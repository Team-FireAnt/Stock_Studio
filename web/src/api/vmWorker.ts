import { loadAlchemy, type Alchemy } from '../../../alchemy/browser/alchemy.js';
import wasm from '../../../alchemy/browser/alchemy.wasm?url';
import type { VmAnswer, VmJob } from './vm';
import { linesOf } from './vmLines';

/**
 * 언어 팀의 VM(alchemy.wasm, #139)을 화면과 다른 스레드에서 돌린다. 돌리는 동안 화면이 멈추지 않는다.
 * 일(VmJob)을 받으면 답(VmAnswer)을 하나 보낸다. 쓰는 법은 저장소의 alchemy/spec/browser.md 에 있다.
 */
const scope = self as unknown as { onmessage: ((event: MessageEvent<VmJob>) => void) | null; postMessage: (answer: VmAnswer) => void };
const vm = loadAlchemy(wasm);

const answer = (alchemy: Alchemy, job: VmJob): Promise<unknown> =>
  job.kind === 'check' ? alchemy.check(job.source) : job.kind === 'run' ? alchemy.run(job.request) : linesOf(alchemy, job.source, job.prices);

scope.onmessage = ({ data: job }) => {
  void vm
    .then((alchemy) => answer(alchemy, job))
    .then((result) => scope.postMessage({ id: job.id, result }), (e: unknown) => scope.postMessage({ id: job.id, error: e instanceof Error ? e.message : String(e) }));
};
