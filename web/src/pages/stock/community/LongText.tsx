import { useEffect, useRef, useState } from 'react';
import styles from './LongText.module.css';

/** 사람이 쓴 글. 여러 줄이 넘으면 접어 둔다. 몇 줄인지는 폭에 따라 달라서 그려진 높이를 재어 정한다 */
export function LongText({ text }: { text: string }) {
  const ref = useRef<HTMLParagraphElement>(null);
  const [open, setOpen] = useState(false);
  const [long, setLong] = useState(false);
  useEffect(() => {
    if (open) return; // 펼친 동안에는 넘치지 않으므로 접기 단추를 그대로 둔다
    const p = ref.current!;
    const measure = new ResizeObserver(() => setLong(p.scrollHeight > p.clientHeight + 1));
    measure.observe(p);
    return () => measure.disconnect();
  }, [open, text]);
  return (
    <>
      <p ref={ref} className={styles.text} data-open={open ? '' : undefined}>{text}</p>
      {long && (
        <button type="button" aria-expanded={open} className={styles.fold} onClick={() => setOpen(!open)}>
          {open ? '접기' : '더 보기'}
        </button>
      )}
    </>
  );
}
