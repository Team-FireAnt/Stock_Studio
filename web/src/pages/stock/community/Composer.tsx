import { useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { num } from '../../../format';
import { useStore } from '../../../state/store';
import { Button, cx, Field, TextField } from '../../../ui';
import styles from './Composer.module.css';
import { fillName, myName, send, useDraft, write } from './drafts';
import { NameMark } from './NameMark';
import { lengthOf } from './words';

export interface ComposerProps {
  /** 보낼 주소. 쓰다 만 글도 주소마다 따로 남긴다 */
  path: string;
  what: '의견' | '댓글';
  placeholder: string;
  longest: number;
  /** 이름을 고치는 칸을 둔다. 없으면 낮은 한 줄이고, 어떤 이름으로 올라가는지만 알려 준다 */
  named?: boolean;
  /** 보내기 전에 끝나야 할 일 */
  ready?: () => Promise<void>;
  /** 올린 글이 화면에 나올 때까지 기다린다 */
  onSent: () => Promise<void>;
}

/** 글이나 댓글을 쓰는 칸. 길게 쓰면 늘어나고, 올리지 못하면 쓴 글을 그대로 둔다 */
export function Composer({ path, what, placeholder, longest, named, ready, onSent }: ComposerProps) {
  const { text, sending, failed } = useDraft(path);
  const name = useStore(myName);
  const [showing, setShowing] = useState(false); // 올렸고, 목록에 나오기를 기다린다. 그동안 다음 글을 쓸 수 있다
  const busy = sending || showing;
  const form = useRef<HTMLFormElement>(null);
  const length = lengthOf(text);
  const focusText = () => form.current?.querySelector('textarea')?.focus();

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    focusText();
    if (length === 0 || !(await send(path, ready))) return;
    setShowing(true);
    await onSent();
    setShowing(false);
  }

  function key(e: KeyboardEvent) {
    // 한글을 조합하는 중의 Enter 는 글자를 마칠 뿐이다. 그때 보내면 비운 칸에 마지막 글자가 다시 들어온다
    if (e.key !== 'Enter' || !(e.ctrlKey || e.metaKey) || e.nativeEvent.isComposing) return;
    e.preventDefault();
    form.current?.requestSubmit();
  }

  return (
    <form ref={form} aria-label={`${what} 쓰기`} className={styles.form} onSubmit={submit}>
      {named && (
        <div className={styles.who}>
          <NameMark name={name} small />
          <TextField
            label="이름" hideLabel size="s" className={styles.name} maxLength={12} value={name}
            onChange={myName.set} onBlur={fillName}
            onKeyDown={(e) => {
              if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
              e.preventDefault(); // 이름만 적었는데 쓰던 글이 올라가지 않게 한다
              focusText();
            }}
          />
        </div>
      )}
      <Field label={what} hideLabel size={named ? 'm' : 's'}>
        {(control) => (
          <textarea
            {...control} rows={1} value={text} placeholder={placeholder} readOnly={sending}
            className={cx(control.className, styles.text, !named && styles.low)}
            onChange={(e) => write(path, e.target.value)}
            onKeyDown={key}
          />
        )}
      </Field>
      <Button
        type="submit" kind={named ? 'primary' : 'normal'} size={named ? 'm' : 's'} busy={busy} className={styles.send}
        data-tip="Ctrl+Enter나 ⌘+Enter로도 올려요"
      >
        등록
      </Button>
      {failed && <p role="alert" className={styles.failed}>{failed}</p>}
      {length > 0 && (!named || length > longest * 0.9) && (
        <p className={styles.note}>
          {!named && <span>{name} 이름으로 올려요</span>}
          {length > longest * 0.9 && (
            <span className={cx(styles.count, length > longest && styles.over)}>
              {num(length)} / {num(longest)}자
            </span>
          )}
        </p>
      )}
    </form>
  );
}
