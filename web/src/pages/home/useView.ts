import { useCallback, useEffect, useMemo, useRef } from 'react';
import { useSearchParams } from 'react-router';
import { readView, toSearch, type View } from './view';

/** 주소에 적힌 표의 모습과, 일부만 바꾸는 함수. 함수는 언제나 같은 것이라 줄마다 넘겨도 다시 그리지 않는다 */
export function useView(): [View, (next: Partial<View>) => void] {
  const [params, setParams] = useSearchParams();
  const view = useMemo(() => readView(params), [params]);
  const latest = useRef({ view, setParams });
  useEffect(() => {
    latest.current = { view, setParams };
  });
  const change = useCallback((next: Partial<View>) => {
    const now = latest.current;
    // 조건을 누를 때마다 뒤로 가기가 쌓이거나 화면이 맨 위로 올라가지 않게 한다
    now.setParams(toSearch({ ...now.view, ...next }), { replace: true, preventScrollReset: true });
  }, []);
  return [view, change];
}
