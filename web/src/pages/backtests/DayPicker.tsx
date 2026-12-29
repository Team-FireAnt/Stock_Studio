import { useState } from 'react';
import { longDay } from '../../format';
import { Button, cx, IconButton, Popover } from '../../ui';
import { monthOf, shiftMonth, weeksOf } from './calendar';
import s from './DayPicker.module.css';

export interface DayPickerProps {
  label: string;
  value: string;
  /** 고를 수 있는 날. 시세가 저장된 거래일이다 */
  days: readonly string[];
  /** 이 날보다 앞은 고르지 못한다 */
  min?: string;
  /** 함께 칠해 보여 줄 기간 */
  range: { from: string; to: string };
  onChange: (day: string) => void;
}

const WEEK = ['일', '월', '화', '수', '목', '금', '토'];

/** "12-29 (화)" */
const dayLabel = (day: string) => `${day.slice(5)} ${longDay(day).split(' ').at(-1)}`;

/** 달력에서 하루를 고르는 버튼. 시세가 없는 날과 고를 수 없는 날은 흐리게 두고 누르지 못한다 */
export function DayPicker({ label, value, ...rest }: DayPickerProps) {
  return (
    <Popover label={`${label} 고르기`} trigger={(props) => <Button {...props} size="s" wide aria-label={value ? `${label} ${longDay(value)}` : label}>{value ? dayLabel(value) : label}</Button>}>
      {(close) => <Calendar {...rest} label={label} value={value} close={close} />}
    </Popover>
  );
}

function Calendar({ label, value, days, min, range, onChange, close }: DayPickerProps & { close: () => void }) {
  const [month, setMonth] = useState(monthOf(value || days.at(-1) || ''));
  const [first, last] = [monthOf(days[0] ?? month), monthOf(days.at(-1) ?? month)];
  const open = new Set(days);
  return (
    <div className={s.calendar}>
      <header className={s.head}>
        <IconButton size="s" icon="chevron-left" label="앞 달" blocked={month <= first} onClick={() => setMonth(shiftMonth(month, -1))} />
        <b aria-live="polite">{month.slice(0, 4)}년 {Number(month.slice(5))}월</b>
        <IconButton size="s" icon="chevron-right" label="다음 달" blocked={month >= last} onClick={() => setMonth(shiftMonth(month, 1))} />
      </header>
      <table className={s.grid} aria-label={`${label}, ${month.slice(0, 4)}년 ${Number(month.slice(5))}월`}>
        <thead>
          <tr>{WEEK.map((name) => <th key={name} scope="col">{name}</th>)}</tr>
        </thead>
        <tbody>
          {weeksOf(month).map((week, i) => (
            <tr key={i}>
              {week.map((day, k) => (
                <td key={day ?? k}>
                  {day && (
                    <button
                      type="button" disabled={!open.has(day) || (min !== undefined && day < min)}
                      className={cx(s.day, day >= range.from && day <= range.to && s.within)}
                      aria-pressed={day === value} aria-label={longDay(day)}
                      onClick={() => {
                        onChange(day);
                        close();
                      }}
                    >
                      {Number(day.slice(8))}
                    </button>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className={s.note}>흐린 날은 장이 쉬었거나 시세가 저장되지 않은 날이에요.</p>
    </div>
  );
}
