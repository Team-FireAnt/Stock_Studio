import { useState } from "react";
import { Icon } from "@/components/Icon";
import { RangeSlider } from "@/components/RangeSlider";
import { classes, NumberField, PopoverButton } from "@/components/ui";
import { number, plainPercent, short } from "@/lib/format";
import { useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { Theme } from "@/lib/types";
import { CHANGE_LIMIT, FILTER_NAME_LIMIT, isFiltered, NO_FILTERS, readFilters, savedFilters, VALUE_END, VALUE_STEPS, valuePlaces, valueRange, writeFilters, type Filters } from "./filters";

type Change = (next: Filters) => void;

function rangeText([min, max]: [number | null, number | null], format: (value: number) => string): string | null {
  if (min === null && max === null) return null;
  if (min === null) return `${format(max!)} 아래`;
  if (max === null) return `${format(min)} 위`;
  return `${format(min)} ~ ${format(max)}`;
}

export function RankingFilters({ filters, onChange, themes }: { filters: Filters; onChange: Change; themes: Theme[] | null }) {
  const theme = themes?.find((item) => item.id === filters.theme);
  const change = rangeText(filters.change, (value) => plainPercent(value, 0));
  const value = rangeText(filters.value, short);
  const price = rangeText(filters.price, (won) => `${number(won)}원`);
  return (
    <div className="filters">
      <Icon name="filter" size={18} />
      <Filter label="시장" now={filters.market === "KOSPI" ? "코스피" : filters.market === "KOSDAQ" ? "코스닥" : null} menu>
        {(close) => ([[null, "모든 시장"], ["KOSPI", "코스피"], ["KOSDAQ", "코스닥"]] as const).map(([market, label]) => (
          <button key={label} type="button" className={classes("menu-item", filters.market === market && "active")} onClick={() => { onChange({ ...filters, market }); close(); }}>{label}</button>
        ))}
      </Filter>
      <Filter label="테마" now={filters.theme ? theme?.name ?? "고른 테마" : null} menu>
        {(close) => (
          <div className="theme-options">
            <button type="button" className={classes("menu-item", !filters.theme && "active")} onClick={() => { onChange({ ...filters, theme: null }); close(); }}>모든 종목</button>
            {themes === null && <p className="menu-note">테마를 아직 받지 못했어요.</p>}
            {themes?.map((item) => <button key={item.id} type="button" className={classes("menu-item", filters.theme === item.id && "active")} onClick={() => { onChange({ ...filters, theme: item.id }); close(); }}>{item.name}</button>)}
          </div>
        )}
      </Filter>
      <Filter label="등락률" now={change}>
        {() => <ChangeFilter filters={filters} onChange={onChange} />}
      </Filter>
      <Filter label="거래대금" now={value}>
        {() => <ValueFilter filters={filters} onChange={onChange} />}
      </Filter>
      <Filter label="가격" now={price}>
        {() => (
          <div className="filter-body">
            <h3>가격</h3>
            <div className="filter-pair">
              <NumberField label="가장 낮은 가격" placeholder="얼마부터" unit="원" buttons={false} value={filters.price[0]} onChange={(min) => onChange({ ...filters, price: [min, filters.price[1]] })} />
              <NumberField label="가장 높은 가격" placeholder="얼마까지" unit="원" buttons={false} value={filters.price[1]} onChange={(max) => onChange({ ...filters, price: [filters.price[0], max] })} />
            </div>
          </div>
        )}
      </Filter>
      {isFiltered(filters) && <button type="button" className="text-button" onClick={() => onChange({ sort: filters.sort, ...NO_FILTERS })}>조건 지우기</button>}
      <SavedFilters filters={filters} onChange={onChange} />
    </div>
  );
}

function Filter({ label, now, menu, children }: { label: string; now: string | null; menu?: boolean; children: (close: () => void) => React.ReactNode }) {
  return (
    <PopoverButton label={`${label} 조건`} buttonClass={classes("filter-button", now && "on")} className={menu ? "menu" : undefined} width={menu ? undefined : 320} button={<>{now ? <><span className="muted">{label}</span> {now}</> : label} <Icon name="down" size={14} /></>}>
      {children}
    </PopoverButton>
  );
}

function ChangeFilter({ filters, onChange }: { filters: Filters; onChange: Change }) {
  const [min, max] = filters.change;
  const value: [number, number] = [min ?? -CHANGE_LIMIT, max ?? CHANGE_LIMIT];
  const set = ([low, high]: [number, number]) => onChange({ ...filters, change: [low <= -CHANGE_LIMIT ? null : low, high >= CHANGE_LIMIT ? null : high] });
  const presets: [string, [number, number]][] = [["오른 종목", [0, CHANGE_LIMIT]], ["5% 넘게 오름", [5, CHANGE_LIMIT]], ["내린 종목", [-CHANGE_LIMIT, 0]], ["5% 넘게 내림", [-CHANGE_LIMIT, -5]]];
  return (
    <div className="filter-body">
      <h3>등락률 <b>{number(value[0])}% ~ {number(value[1])}%</b></h3>
      <RangeSlider min={-CHANGE_LIMIT} max={CHANGE_LIMIT} value={value} onChange={set} labels={["가장 낮은 등락률", "가장 높은 등락률"]} />
      <div className="chip-row">{presets.map(([label, range]) => <button key={label} type="button" className={classes("chip small", range[0] === value[0] && range[1] === value[1] && "active")} onClick={() => set(range)}>{label}</button>)}</div>
    </div>
  );
}

function ValueFilter({ filters, onChange }: { filters: Filters; onChange: Change }) {
  const [min, max] = filters.value;
  const value = valuePlaces(filters.value);
  const set = (places: [number, number]) => onChange({ ...filters, value: valueRange(places) });
  const text = (place: number) => (place === 0 || place === VALUE_END ? "모두" : `${VALUE_STEPS[place - 1].toLocaleString("ko-KR")}억`);
  return (
    <div className="filter-body">
      <h3>거래대금 <b>{text(value[0])} ~ {text(value[1])}</b></h3>
      <RangeSlider min={0} max={VALUE_END} value={value} onChange={set} labels={["가장 적은 거래대금", "가장 많은 거래대금"]} />
      <div className="chip-row">{[100, 500, 1000, 5000].map((eok) => <button key={eok} type="button" className={classes("chip small", min === eok * 1e8 && max === null && "active")} onClick={() => onChange({ ...filters, value: [eok * 1e8, null] })}>{eok.toLocaleString("ko-KR")}억 넘게</button>)}</div>
    </div>
  );
}

/** 고른 조건에 이름을 붙여 이 브라우저에 저장한다. */
function SavedFilters({ filters, onChange }: { filters: Filters; onChange: Change }) {
  const saved = useStore(savedFilters);
  const [name, setName] = useState("");
  const query = writeFilters(filters).toString();
  const save = () => {
    const label = name.trim();
    if (!label) return;
    savedFilters.set((now) => [...now.filter((item) => item.name !== label), { name: label, query }]);
    setName("");
    showToast(`"${label}" 조건을 저장했어요.`, "good");
  };
  return (
    <PopoverButton label="저장한 조건" buttonClass="filter-button" width={300} button={<>저장한 조건{saved.length > 0 && ` ${saved.length}`} <Icon name="down" size={14} /></>}>
      {(close) => (
        <div className="filter-body">
          {saved.length === 0 && <p className="muted small-text">자주 보는 조건에 이름을 붙여 두면 여기서 바로 불러와요.</p>}
          <ul>
            {saved.map((item) => (
              <li key={item.name} className="row">
                <button type="button" className={classes("menu-item grow", item.query === query && "active")} onClick={() => { onChange(readFilters(new URLSearchParams(item.query))); close(); }}>{item.name}</button>
                <button type="button" className="icon-button" aria-label={`${item.name} 지우기`} onClick={() => savedFilters.set((now) => now.filter((other) => other.name !== item.name))}><Icon name="close" size={16} /></button>
              </li>
            ))}
          </ul>
          <form className="row" onSubmit={(event) => { event.preventDefault(); save(); }}>
            <input className="input" value={name} maxLength={FILTER_NAME_LIMIT} placeholder="지금 조건의 이름" aria-label="지금 조건의 이름" onChange={(event) => setName(event.target.value)} />
            <button type="submit" className="button primary" disabled={!name.trim()}>저장</button>
          </form>
        </div>
      )}
    </PopoverButton>
  );
}
