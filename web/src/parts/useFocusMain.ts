import { useCallback, useEffect, useState } from 'react';

/**
 * 끝내기나 지우기처럼 누른 버튼까지 사라지는 일을 마친 뒤에 부른다. 초점을 본문에 두어, 다음 Tab 이 옆 칸이 아니라 이 화면의
 * 처음부터 이어진다. 창이 열려 있으면 본문이 초점을 받지 못하므로 그 창을 품은 부품에서 쓴다. 안쪽 창이 닫힌 다음에 옮긴다.
 */
export function useFocusMain(): () => void {
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    if (asked) document.querySelector('main')?.focus({ preventScroll: true });
  }, [asked]);
  return useCallback(() => setAsked((n) => n + 1), []);
}
