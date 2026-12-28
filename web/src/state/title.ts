import { useEffect } from 'react';

const NAME = 'Stock Studio';
let page = NAME;

/** 화면마다 정해진 제목. App.tsx 가 화면을 바꿀 때 한 번 정한다 */
export function usePageTitle(title: string) {
  useEffect(() => {
    document.title = page = `${title} · ${NAME}`;
  }, [title]);
}

/** 더 자세한 탭 제목. useTitle(stock?.name). 아직 모르면 비워 두고, 화면을 떠나면 화면의 제목으로 돌아간다 */
export function useTitle(title: string | null | undefined) {
  useEffect(() => {
    if (!title) return;
    document.title = `${title} · ${NAME}`;
    return () => void (document.title = page);
  }, [title]);
}
