import type { KeyboardEvent } from 'react';
import type { Timeframe } from '../api/types';
import { frameName, isMinutes, MINUTES, TF_LABEL } from '../chart';
import { useStore } from '../state/store';
import { cx, Menu } from '../ui';
import styles from './FramePicker.module.css';
import { lastMinutes } from './timeframe';

export interface FramePickerProps {
  /** 무엇의 단위를 고르는지. 화면 낭독기가 읽는다 */
  label: string;
  /** 지금 단위. 차트마다 달라서 하나로 말할 수 없으면 null */
  value: Timeframe | null;
  onChange: (tf: Timeframe) => void;
  className?: string;
}

const BEFORE = ['1d', '1w', '1mo', '1y'] as const;

/** 좌우 화살표로 옮겨 다닌다. Tab 은 고른 것에만 멈춰서 도구 줄을 빨리 지나간다 */
function move(e: KeyboardEvent<HTMLElement>) {
  const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
  const units = [...e.currentTarget.querySelectorAll<HTMLElement>(':scope > button')];
  const at = units.indexOf(document.activeElement as HTMLElement);
  // 초점이 버튼에 없으면 열린 목록 안에 있다. 그때 Esc 는 목록만 닫고, 이 차트를 담은 순위 표의 줄까지 접지 않는다
  if (at < 0 && e.key === 'Escape') e.stopPropagation();
  if (!step || at < 0) return;
  e.preventDefault();
  units.at((at + step) % units.length)!.focus();
}

/** 차트의 단위: 일, 주, 월, 년, 분, 틱. 분은 고르면 "5분"처럼 바뀌고, 한 번 더 누르면 몇 분인지 고르는 목록이 열린다 */
export function FramePicker({ label, value, onChange, className }: FramePickerProps) {
  const last = useStore(lastMinutes);
  const minutes = value !== null && isMinutes(value) ? value : null;
  const unit = (tf: Timeframe) => (
    <button
      key={tf} type="button" aria-label={frameName(tf)} aria-pressed={tf === value}
      tabIndex={tf === (value ?? BEFORE[0]) ? 0 : -1} onClick={() => onChange(tf)}
    >
      {TF_LABEL[tf]}
    </button>
  );
  return (
    <div role="group" aria-label={label} className={cx(styles.group, className)} onKeyDown={move}>
      {BEFORE.map(unit)}
      <Menu
        label="몇 분봉"
        // 고르기 전에는 그냥 버튼이다. 고른 뒤에도 같은 버튼이라야 초점을 잃지 않는다
        trigger={({ ref, ...opens }) => (
          <button
            ref={ref} type="button" className={styles.minutes} aria-pressed={minutes !== null} tabIndex={minutes ? 0 : -1}
            {...(minutes
              ? { ...opens, 'aria-label': `${frameName(minutes)}, 다른 분봉 고르기` }
              : {
                'aria-label': '분봉',
                onClick: (e) => {
                  e.preventDefault(); // 누르는 사이에 목록을 여는 버튼으로 바뀐다. 막지 않으면 한 번에 목록까지 열린다
                  onChange(last);
                },
              })}
          >
            {minutes ? TF_LABEL[minutes] : '분'}
            {minutes && <svg aria-hidden width="7" height="4"><path d="M0 0h7L3.5 4Z" /></svg>}
          </button>
        )}
        items={MINUTES.map((tf) => ({
          label: TF_LABEL[tf], checked: tf === minutes,
          onSelect: () => {
            lastMinutes.set(tf);
            onChange(tf);
          },
        }))}
      />
      {unit('tick')}
    </div>
  );
}
