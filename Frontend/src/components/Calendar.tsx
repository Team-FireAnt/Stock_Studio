import { useEffect, useRef, useState } from "react";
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

/** 달력 하나. "2026년 12월"을 누르면 달을, "2026년"을 누르면 연도를 고르는 작은 창이 달력 위에 뜬다. */
export function Calendar({ value, onChange, enabled, range, first, last }: {
  value: string | null; onChange: (day: string) => void; enabled: (day: string) => boolean;
  /** 고른 기간을 옅게 칠한다. */
  range?: [from: string, to: string] | null; first?: string; last?: string;
}) {
  const start = value ?? last ?? "2026-01-01";
  const [year, setYear] = useState(Number(start.slice(0, 4)));
  const [month, setMonth] = useState(Number(start.slice(5, 7)));
  // 달이나 연도를 고르는 작은 창. 고르기 전에는 달력의 달을 바꾸지 않아서, 창 바깥을 누르면 보던 달로 돌아간다.
  const [pick, setPick] = useState<{ level: "month" | "year"; year: number } | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const picking = pick !== null;
  useEffect(() => {
    if (!picking) return;
    // 작은 창의 바깥이면 달력 위의 안내 글을 눌러도 돌아간다.
    const press = (event: PointerEvent) => {
      if (!panel.current?.contains(event.target as Node)) setPick(null);
    };
    document.addEventListener("pointerdown", press, true);
    return () => document.removeEventListener("pointerdown", press, true);
  }, [picking]);
  const move = (step: number) => {
    const next = year * 12 + (month - 1) + step;
    setYear(Math.floor(next / 12));
    setMonth((next % 12) + 1);
  };
  const firstMonth = first?.slice(0, 7);
  const lastMonth = last?.slice(0, 7);
  const outside = (from: string, to: string) => (firstMonth !== undefined && to < firstMonth) || (lastMonth !== undefined && from > lastMonth);

  const open = `${year}-${two(month)}-01`;
  const lead = weekdayOf(open);
  const length = new Date(Date.UTC(year, month, 0)).getUTCDate();

  return (
    <div className="calendar">
      <div className="calendar-head">
        <button type="button" className="icon-button" aria-label="앞 달" onClick={() => move(-1)}><Icon name="left" size={18} /></button>
        <button type="button" className="calendar-title" aria-expanded={pick !== null} onClick={() => setPick({ level: "month", year })}>
          {year}년 {month}월 <Icon name="down" size={14} />
        </button>
        <button type="button" className="icon-button" aria-label="뒤 달" onClick={() => move(1)}><Icon name="right" size={18} /></button>
      </div>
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
      {pick && (
        <div className="calendar-over">
          <div ref={panel} className="calendar-pick" role="group" aria-label={pick.level === "month" ? "달 고르기" : "연도 고르기"}>
            <MonthYear
              pick={pick} setPick={setPick} year={year} month={month} outside={outside}
              onMonth={(nextYear, nextMonth) => { setYear(nextYear); setMonth(nextMonth); setPick(null); }}
            />
          </div>
        </div>
      )}
    </div>
  );
}

type Pick = { level: "month" | "year"; year: number };

function MonthYear({ pick, setPick, year, month, outside, onMonth }: {
  pick: Pick; setPick: (pick: Pick) => void; year: number; month: number;
  outside: (from: string, to: string) => boolean; onMonth: (year: number, month: number) => void;
}) {
  const months = pick.level === "month";
  const decade = Math.floor(pick.year / 12) * 12;
  const step = months ? 1 : 12;
  return (
    <>
      <div className="calendar-head">
        <button type="button" className="icon-button" aria-label={months ? "앞 해" : "앞 연도들"} onClick={() => setPick({ ...pick, year: pick.year - step })}><Icon name="left" size={18} /></button>
        <button type="button" className="calendar-title" onClick={() => setPick({ ...pick, level: months ? "year" : "month" })}>
          {months ? `${pick.year}년` : `${decade}년 ~ ${decade + 11}년`} <Icon name="down" size={14} />
        </button>
        <button type="button" className="icon-button" aria-label={months ? "뒤 해" : "뒤 연도들"} onClick={() => setPick({ ...pick, year: pick.year + step })}><Icon name="right" size={18} /></button>
      </div>
      <div className="calendar-months">
        {months
          ? Array.from({ length: 12 }, (_, index) => {
            const key = `${pick.year}-${two(index + 1)}`;
            return <button key={key} type="button" disabled={outside(key, key)} aria-pressed={pick.year === year && index + 1 === month} onClick={() => onMonth(pick.year, index + 1)}>{index + 1}월</button>;
          })
          : Array.from({ length: 12 }, (_, index) => decade + index).map((item) => (
            <button key={item} type="button" disabled={outside(`${item}-01`, `${item}-12`)} aria-pressed={item === year} onClick={() => setPick({ level: "month", year: item })}>{item}년</button>
          ))}
      </div>
    </>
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
