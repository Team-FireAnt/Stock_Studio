import { useState } from "react";
import { api } from "@/lib/api";
import { addDays, dayLabel, marketState, weekdayOf } from "@/lib/clock";
import { useQuery } from "@/lib/query";
import { useStore } from "@/lib/store";
import { Icon } from "./Icon";
import { classes, PopoverButton } from "./ui";

// 날짜 고르기. 시세가 없는 날은 고를 수 없다(FE-BT-02).

export interface MarketDay { day: string; ready: boolean }

/** 시세가 있는 거래일. 이른 날부터. */
export function useMarketDays() {
  return useQuery<{ days: MarketDay[] }>("/api/market/days", () => api.get<{ days: MarketDay[] }>("/api/market/days"), { fresh: 300_000, persist: true });
}

const two = (value: number) => String(value).padStart(2, "0");
const HEAD = ["일", "월", "화", "수", "목", "금", "토"];

/** 달력 하나. "2026년 12월"을 누르면 달을, "2026년"을 누르면 연도를 고른다. */
export function Calendar({ value, onChange, enabled, range, first, last }: {
  value: string | null; onChange: (day: string) => void; enabled: (day: string) => boolean;
  /** 고른 기간을 옅게 칠한다. */
  range?: [from: string, to: string] | null; first?: string; last?: string;
}) {
  const start = value ?? last ?? "2026-01-01";
  const [year, setYear] = useState(Number(start.slice(0, 4)));
  const [month, setMonth] = useState(Number(start.slice(5, 7)));
  const [level, setLevel] = useState<"day" | "month" | "year">("day");
  const move = (step: number) => {
    if (level === "year") setYear((now) => now + step * 12);
    else if (level === "month") setYear((now) => now + step);
    else {
      const next = year * 12 + (month - 1) + step;
      setYear(Math.floor(next / 12));
      setMonth((next % 12) + 1);
    }
  };
  const firstMonth = first?.slice(0, 7);
  const lastMonth = last?.slice(0, 7);
  const outside = (from: string, to: string) => (firstMonth !== undefined && to < firstMonth) || (lastMonth !== undefined && from > lastMonth);
  const decade = Math.floor(year / 12) * 12;

  const open = `${year}-${two(month)}-01`;
  const lead = weekdayOf(open);
  const length = new Date(Date.UTC(year, month, 0)).getUTCDate();

  return (
    <div className="calendar">
      <div className="calendar-head">
        <button type="button" className="icon-button" aria-label="앞으로" onClick={() => move(-1)}><Icon name="left" size={18} /></button>
        <button type="button" className="calendar-title" onClick={() => setLevel((now) => (now === "day" ? "month" : now === "month" ? "year" : "day"))}>
          {level === "day" ? `${year}년 ${month}월` : level === "month" ? `${year}년` : `${decade}년 ~ ${decade + 11}년`} <Icon name="down" size={14} />
        </button>
        <button type="button" className="icon-button" aria-label="뒤로" onClick={() => move(1)}><Icon name="right" size={18} /></button>
      </div>
      {level === "day" && (
        <div className="calendar-days" role="grid">
          {HEAD.map((name) => <span key={name} className="faint">{name}</span>)}
          {Array.from({ length: lead }, (_, index) => <span key={`lead-${index}`} />)}
          {Array.from({ length }, (_, index) => {
            const day = addDays(open, index);
            const inside = range && day >= range[0] && day <= range[1];
            return (
              <button key={day} type="button" disabled={!enabled(day)} aria-label={dayLabel(day, true)} aria-pressed={day === value} className={classes(inside && "inside")} onClick={() => onChange(day)}>{index + 1}</button>
            );
          })}
        </div>
      )}
      {level === "month" && (
        <div className="calendar-months">
          {Array.from({ length: 12 }, (_, index) => {
            const key = `${year}-${two(index + 1)}`;
            return <button key={key} type="button" disabled={outside(key, key)} aria-pressed={index + 1 === month} onClick={() => { setMonth(index + 1); setLevel("day"); }}>{index + 1}월</button>;
          })}
        </div>
      )}
      {level === "year" && (
        <div className="calendar-months">
          {Array.from({ length: 12 }, (_, index) => decade + index).map((item) => (
            <button key={item} type="button" disabled={outside(`${item}-01`, `${item}-12`)} aria-pressed={item === year} onClick={() => { setYear(item); setLevel("month"); }}>{item}년</button>
          ))}
        </div>
      )}
    </div>
  );
}

/** 하루를 고르는 단추. 양옆의 화살표는 시세가 있는 앞뒤 날로 간다. */
export function DayPicker({ value, onChange, days, label = "날짜" }: { value: string; onChange: (day: string) => void; days: string[]; label?: string }) {
  const today = useStore(marketState)?.day;
  const known = new Set(days);
  const at = days.indexOf(value);
  const before = at > 0 ? days[at - 1] : days.filter((day) => day < value).at(-1);
  const after = at >= 0 ? days[at + 1] : days.find((day) => day > value);
  return (
    <div className="day-picker">
      <button type="button" className="icon-button" aria-label="앞 거래일" disabled={!before} onClick={() => before && onChange(before)}><Icon name="left" size={18} /></button>
      <PopoverButton label={label} buttonClass="day-button" button={<>{dayLabel(value)}{value === today && " 오늘"} <Icon name="down" size={16} /></>}>
        {(close) => <Calendar value={value} enabled={(day) => known.has(day)} first={days[0]} last={days.at(-1)} onChange={(day) => { onChange(day); close(); }} />}
      </PopoverButton>
      <button type="button" className="icon-button" aria-label="뒤 거래일" disabled={!after} onClick={() => after && onChange(after)}><Icon name="right" size={18} /></button>
    </div>
  );
}
