import { useEffect, useId, useRef, type ReactNode } from 'react';
import { cx } from './cx';
import { IconButton } from './Button';
import styles from './Dialog.module.css';

export interface DialogProps {
  open: boolean;
  /** 닫기 버튼, Esc, 바깥 누르기. 여기서 open 을 false 로 바꾼다 */
  onClose: () => void;
  title: string;
  /** 폭. s 400px, m 560px, l 840px */
  size?: 's' | 'm' | 'l';
  /** 아래 오른쪽에 놓는 버튼들. 가장 중요한 것을 맨 뒤에 둔다 */
  footer?: ReactNode;
  className?: string;
  children?: ReactNode;
}

/**
 * 다른 일을 멈추고 답을 받는 창. 브라우저의 dialog 를 쓰므로 뒤 화면은 눌리지 않고 Tab 은 창 안에서만 돌며, 닫으면
 * 초점이 열기 전 자리로 돌아간다. 처음 초점은 내용의 첫 입력 칸이나 버튼에 간다.
 */
export function Dialog({ open, onClose, title, size = 'm', footer, className, children }: DialogProps) {
  const id = useId();
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (open && !dialog?.open) dialog?.showModal();
    if (!open) dialog?.close();
  }, [open]);

  return (
    <dialog
      ref={ref} aria-labelledby={id} className={cx(styles.dialog, styles[size], className)}
      onCancel={(e) => {
        if (e.target !== e.currentTarget) return; // 안에 든 다른 창이나 파일 고르기를 그만둔 것이다
        e.preventDefault(); // 닫을지는 부르는 쪽이 정한다
        onClose();
      }}
      onClose={(e) => e.target === e.currentTarget && open && onClose()}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      {open && (
        <div className={styles.box}>
          <h2 id={id} className={styles.title}>
            {title}
          </h2>
          <div className={styles.body}>{children}</div>
          {footer && <div className={styles.footer}>{footer}</div>}
          {/* 처음 초점이 닫기에 가지 않도록 맨 뒤에 둔다 */}
          <IconButton icon="close" label="닫기" className={styles.close} onClick={onClose} />
        </div>
      )}
    </dialog>
  );
}
