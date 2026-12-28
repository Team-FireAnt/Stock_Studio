/** 하는 중에 또 부르면 끝난 뒤에 한 번만 더 한다. 돌려준 약속은 부른 다음에 시작한 일이 끝나야 끝난다. job 은 실패하지 않아야 한다 */
export function inTurn(job: () => Promise<void>): () => Promise<void> {
  let running: Promise<void> | null = null;
  let waiting: Promise<void> | null = null;
  const start = () => (running = job().finally(() => (running = null)));
  return () => {
    if (!running) return start();
    return (waiting ??= running.then(() => {
      waiting = null;
      return start();
    }));
  };
}
