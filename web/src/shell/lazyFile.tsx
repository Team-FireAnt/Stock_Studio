import { lazy, type ComponentType } from 'react';

/** 화면 파일을 받지 못했다. 그리다가 난 오류와 달리, 다시 받으면 풀린다 */
export class FileError extends Error {}

const failures = new Set<() => void>();

/**
 * 처음 그릴 때 파일을 받는 화면. React.lazy 는 받지 못한 일도 끝까지 기억해서, 서버가 돌아와도 그 화면이 열리지 않는다.
 * 여기서는 PageError 가 실패를 알린 뒤에 잊고, 다음에 그릴 때 다시 받는다. Suspense 안에 둔다.
 */
export function lazyFile<P extends object>(load: () => Promise<{ default: ComponentType<P> }>): ComponentType<P> {
  const read = () =>
    load().catch((e: unknown) => {
      failures.add(renew);
      throw new FileError(e instanceof Error ? e.message : String(e));
    });
  let Part = lazy(read);
  const renew = () => {
    Part = lazy(read);
  };
  return (props) => <Part {...props} />;
}

/** 받지 못한 파일들을 다음에 그릴 때 다시 받게 한다 */
export function forgetFailures() {
  failures.forEach((renew) => renew());
  failures.clear();
}
