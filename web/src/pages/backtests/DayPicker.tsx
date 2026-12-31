import { useState, type RefObject } from 'react';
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
  /** 달력을 이것 아래에 띄운다. 없으면 버튼 아래다 */
  anchor?: RefObject<Element | null>;
}

const WEEK = ['일', '월', '화', '수', '목', '금', '토'];

/** "12-29 (화)" */
const dayLabel = (day: string) => `${day.slice(5)} ${longDay(day).split(' ').at(-1)}`;

/** 달력에서 하루를 고르는 버튼. 시세가 없는 날과 고를 수 없는 날은 흐리게 두고 누르지 못한다 */
export function DayPicker({ label, value, anchor, ...rest }: DayPickerProps) {
  return (
    <Popover label={`${label} 고르기`} anchor={anchor} trigger={(props) => <Button {...props} size="s" wide aria-label={value ? `${label} ${longDay(value)}` : label}>{value ? dayLabel(value) : label}</Button>}>
      {(close) => <Calendar {...rest} label={label} value={value} close={close} />}
    </Popover>
  );
}

function Calendar({ label, value, days, min, range, onChange, close }: Omit<DayPickerProps, 'anchor'> & { close: () => void }) {
  const [month, setMonth] = useState(monthOf(value || days.at(-1) || ''));
  const [first, last] = [monthOf(days[0] ?? month), monthOf(days.at(-1) ?? month)];
  const [view, setView] = useState<'days' | 'months' | 'years'>('days');
  const open = new Set(days);
  const year = month.slice(0, 4);
  const within = (m: string) => (m < first ? first : m > last ? last : m);
  if (view === 'years') {
    const years = Array.from({ length: Number(last.slice(0, 4)) - Number(first.slice(0, 4)) + 1 }, (_, i) => String(Number(first.slice(0, 4)) + i));
    return (
      <div className={s.calendar}>
        <header className={s.head}><b className={s.alone}>연도 고르기</b></header>
        <div className={s.cells} role="group" aria-label={`${label}, 연도`}>
          {years.map((y) => (
            <button
              key={y} type="button" className={s.day} aria-pressed={y === year}
              onClick={() => {
                setMonth(within(`${y}-${month.slice(5)}`));
                setView('months');
              }}
            >
              {y}년
            </button>
          ))}
        </div>
      </div>
    );
  }
  if (view === 'months') {
    return (
      <div className={s.calendar}>
        <header className={s.head}>
          <IconButton size="s" icon="chevron-left" label="앞 해" blocked={year <= first.slice(0, 4)} onClick={() => setMonth(within(shiftMonth(month, -12)))} />
          <button type="button" className={s.title} aria-label={`${year}년. 연도 고르기`} onClick={() => setView('years')}>{year}년</button>
          <IconButton size="s" icon="chevron-right" label="다음 해" blocked={year >= last.slice(0, 4)} onClick={() => setMonth(within(shiftMonth(month, 12)))} />
        </header>
        <div className={s.cells} role="group" aria-label={`${label}, ${year}년의 달`}>
          {Array.from({ length: 12 }, (_, i) => `${year}-${String(i + 1).padStart(2, '0')}`).map((m) => (
            <button
              key={m} type="button" className={s.day} disabled={m < first || m > last} aria-pressed={m === month}
              onClick={() => {
                setMonth(m);
                setView('days');
              }}
            >
              {Number(m.slice(5))}월
            </button>
          ))}
        </div>
        <p className={s.note}>흐린 달은 시세가 저장되지 않은 달이에요.</p>
      </div>
    );
  }
  return (
    <div className={s.calendar}>
      <header className={s.head}>
        <IconButton size="s" icon="chevron-left" label="앞 달" blocked={month <= first} onClick={() => setMonth(shiftMonth(month, -1))} />
        <button type="button" className={s.title} aria-live="polite" aria-label={`${year}년 ${Number(month.slice(5))}월. 달 고르기`} onClick={() => setView('months')}>
          {year}년 {Number(month.slice(5))}월
        </button>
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
