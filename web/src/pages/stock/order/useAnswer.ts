import { useLayoutEffect, useRef, useState } from 'react';
import { toast } from '../../../state/toast';

/**
 * 버튼 위에 적을 답. 답은 물어본 그대로 남아 있는 동안에만 맞는 말이라, about 이 달라지면 보이지 않는다.
 * 답이 오기 전에 칸을 고쳤거나 창을 떠났으면 적을 자리가 없으므로 화면 아래 알림으로 알린다.
 */
export function useAnswer(about: string) {
  const [told, setTold] = useState<{ text: string; about: string } | null>(null);
  const shown = useRef<string | null>(null);
  useLayoutEffect(() => {
    shown.current = about;
    return () => {
      shown.current = null;
    };
  }, [about]);

  /** 물어본 것이 아직 그대로 보이는지 */
  const still = (asked: string) => shown.current === asked;
  return {
    text: told?.about === about ? told.text : null,
    still,
    clear: () => setTold(null),
    /** 바로 적는다. 칸을 고치면서 적을 때는 고친 뒤의 about 을 준다 */
    say: (text: string, at = about) => setTold({ text, about: at }),
    /** 서버가 하지 못했다고 답했다. title 은 무엇을 부탁했는지다 */
    refuse(asked: string, text: string, title: string) {
      if (still(asked)) setTold({ text, about: asked });
      else toast({ level: 'bad', title, text });
    },
  };
}
