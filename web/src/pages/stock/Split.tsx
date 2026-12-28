import { share } from '../../format';
import { portion } from './flow';
import styles from './Split.module.css';

export interface SplitProps {
  label: string;
  parts: { name: string; value: number; text: string; color: string }[];
}

/** 전체가 몇 대 몇으로 나뉘는지. 막대에는 글자를 넣지 않고, 이름과 값은 아래에 적는다 */
export function Split({ label, parts }: SplitProps) {
  const whole = parts.reduce((n, p) => n + p.value, 0);
  return (
    <div role="group" aria-label={label}>
      <div className={styles.bar} aria-hidden>
        {parts.map((p) => p.value > 0 && <i key={p.name} style={{ flexGrow: p.value, background: p.color }} />)}
      </div>
      <dl className={styles.parts}>
        {parts.map((p) => (
          <div key={p.name}>
            <dt><i style={{ background: p.color }} />{p.name}</dt>
            <dd>{share(portion(p.value, whole))}</dd>
            <dd>{p.text}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
