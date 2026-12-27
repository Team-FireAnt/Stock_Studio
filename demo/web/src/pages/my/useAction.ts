import { useState } from 'react';

/** 서버에 쓰는 일 하나. 하는 동안 busy 이고, 실패하면 error 에 그대로 보여 줄 문장이 있다 */
export function useAction() {
  const [state, setState] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });
  /** 끝까지 했으면 true */
  async function run(job: () => Promise<unknown>): Promise<boolean> {
    setState({ busy: true, error: null });
    let error: string | null = null;
    try {
      await job();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
    setState({ busy: false, error });
    return error === null;
  }
  return { ...state, run };
}
