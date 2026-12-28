import { longDay } from '../../format';
import { useStatus } from '../../state/status';
import { IconButton, Select } from '../../ui';
import styles from './DayPicker.module.css';

export interface DayPickerProps {
  day: string;
  /** 시세가 저장된 날. 오래된 것부터 */
  days: readonly string[];
  onChange: (day: string) => void;
}

/** 저장된 날 가운데 하나를 고른다. 이 줄 아래의 모든 숫자와 그래프가 그날의 것이다 */
export function DayPicker({ day, days, onChange }: DayPickerProps) {
  const today = useStatus()?.day;
  const at = days.indexOf(day);
  const move = (to: number) => ({ disabled: !days[to], onClick: () => onChange(days[to]!) });
  const all = at < 0 ? [...days, day].sort() : days; // 주소에 적힌 날이 저장되지 않은 날일 수 있다
  return (
    <div className={styles.picker}>
      <h2>{longDay(day)} 시세</h2>
      <div className={styles.tools}>
        <IconButton icon="chevron-left" size="s" label="앞 거래일" {...move(at < 0 ? -1 : at - 1)} />
        <Select
          label="볼 날" hideLabel size="s" value={day} onChange={onChange} className={styles.select}
          options={all.toReversed().map((d) => ({ value: d, label: d === today ? `${longDay(d)} · 최근` : longDay(d) }))}
        />
        <IconButton icon="chevron-right" size="s" label="다음 거래일" {...move(at < 0 ? -1 : at + 1)} />
      </div>
    </div>
  );
}
