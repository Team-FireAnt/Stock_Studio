import { useEffect, useId, useRef, type CSSProperties } from 'react';
import type { Light } from '../api/types';
import { hm } from '../format';
import { cx, IconButton, Lamp, Popover } from '../ui';
import { phrases, sentence, type CardNow, type ChipNow } from './cards';
import { ChipEditor } from './ChipEditor';
import { LABELS, placeOf } from './chips';
import styles from './Condition.module.css';
import { applyEdits } from './edits';
import { Problems } from './Problems';

/** 디버거의 신호등에는 since 가 없다 */
export type LightNow = Omit<Light, 'since'> & Partial<Pick<Light, 'since'>>;

interface Props {
  item: CardNow;
  /** 지금 코드 */
  source: string;
  /** 지금 코드의 컴파일 결과로 만든 카드인지. 아니면 지우거나 고칠 자리가 어긋나 있을 수 있다 */
  settled: boolean;
  light?: LightNow;
  /** 코드의 커서가 이 조건에 있는지 */
  active: boolean;
  /** 대화로 방금 바뀐 조건인지 */
  changed: boolean;
  /** 지웠다가 방금 되돌린 조건인지 */
  restored: boolean;
  onChange?: (source: string) => void;
  onRemove: () => void;
  onHoverLine?: (line: number | null) => void;
  onLine?: (line: number) => void;
}

/** 조건 하나. 문장, 지금 상태, 문제, 지우기 */
export function Condition({
  item, source, settled, light, active, changed, restored, onChange, onRemove, onHoverLine, onLine,
}: Props) {
  const id = useId();
  const trash = useRef<HTMLButtonElement>(null);
  // 사라진 되돌리기 버튼에 있던 초점을 이어받는다. 그 사이에 다른 곳으로 옮겨 간 초점은 빼앗지 않는다
  useEffect(() => {
    if (restored && document.activeElement === document.body) trash.current?.focus();
  }, [restored]);
  const { card, parts, from, problems } = item;
  const enter = () => onHoverLine?.(from);
  const leave = () => onHoverLine?.(null);
  return (
    <li
      className={cx(styles.card, active && styles.active, light?.state && styles.lit)}
      style={{ '--depth': card.depth } as CSSProperties} data-changed={changed || undefined}
      onPointerEnter={enter} onPointerLeave={leave} onFocus={enter} onBlur={leave}
    >
      {light && <div className={styles.lamp}><Lamp state={light.state} /></div>}
      <div className={styles.body}>
        <div id={id} className={styles.sentence}>
          {phrases(parts).map((p, i) =>
            typeof p === 'string' ? p : (
              <span key={i} className={styles.phrase}>
                {p.before}
                <Value value={p.value} item={item} source={source} onChange={onChange} />
                {p.after}
              </span>
            ),
          )}
          {changed && <span className={styles.changed}>방금 바뀜</span>}
        </div>
        {light && <State light={light} />}
        <Problems {...{ problems, source, onChange, settled, onLine }} />
      </div>
      {onChange && card.remove.length > 0 && (
        <IconButton
          ref={trash} icon="trash" size="s" label="지우기" aria-describedby={id} className={styles.remove}
          disabled={!settled} onClick={onRemove}
        />
      )}
    </li>
  );
}

/** 판이 열리면 있던 값을 모두 골라 둔다. 바로 새 값을 치면 된다 */
function firstField(panel: HTMLElement): HTMLElement | null {
  const input = panel.querySelector('input');
  input?.select();
  return input ?? panel.querySelector<HTMLElement>('[aria-pressed="true"]');
}

/** 문장 안의 값. 누르면 그 자리에서 고친다 */
function Value({ value, item, source, onChange }: Pick<Props, 'item' | 'source' | 'onChange'> & { value: ChipNow }) {
  const { chip, text, at } = value;
  const code = at ? source.slice(at.start, at.end) : chip.source;
  const shown = (
    <>
      {chip.kind === 'color' && <span className={styles.dot} style={{ background: `var(--c-${code})` }} />}
      {text || '빈 글자'}
    </>
  );
  if (!onChange) return <strong className={styles.value}>{shown}</strong>;
  return (
    <Popover
      label={`${LABELS[chip.kind]} 고치기`} className={styles.panel}
      firstFocus={firstField}
      trigger={(props) => (
        <button type="button" {...props} className={styles.chip} disabled={!at}>
          {shown}
        </button>
      )}
    >
      {(close) => (
        <ChipEditor
          key={sentence(item.parts)} // 대화로 이 자리의 문장이 바뀌면 치던 값을 버린다. 다른 조건에 들어가면 안 된다
          kind={chip.kind} source={code} place={placeOf(item.card.section, source.slice(0, at?.start ?? 0))}
          onSave={(next) => {
            close();
            if (at && next !== code) onChange(applyEdits(source, [{ ...at, text: next }]));
          }}
        />
      )}
    </Popover>
  );
}

const WORD = { on: '켜짐', off: '꺼짐', none: '값 없음' };
const wordOf = (state: boolean | null) => WORD[state === null ? 'none' : state ? 'on' : 'off'];

function State({ light: { state, value, since, members } }: { light: LightNow }) {
  return (
    <>
      <p className={styles.state}>
        <span className={cx(state && styles.onText)}>{wordOf(state)}</span>
        {value && <span>{value}</span>}
        {since && <span>{hm(since)}부터</span>}
      </p>
      {members.length > 0 && (
        <details className={styles.members}>
          <summary>
            {members.length}종목 가운데 {members.filter((m) => m.state).length}종목 켜짐
          </summary>
          <ul>
            {members.map((m) => (
              <li key={m.symbol}>
                <Lamp state={m.state} small />
                <span>{m.name}</span>
                <span className="sr-only">{wordOf(m.state)}</span>
                <span className={styles.memberValue}>{m.value}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
