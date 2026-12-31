import type { Theme } from '../../api/types';
import { pct } from '../../format';
import { ChipButton, Icon, Menu, Popover, type TriggerProps } from '../../ui';
import { RangeForm } from './RangeForm';
import { SavedChips } from './SavedChips';
import styles from './FilterBar.module.css';
import { FILTERS, filterText, type FilterKind, type Filters } from './view';

interface FilterBarProps {
  filters: Filters;
  onChange: (next: Filters) => void;
  /** 고를 수 있는 테마. 아직 읽지 못했으면 비어 있다 */
  themes: readonly Theme[];
}

/** 표를 거르는 조건. 걸린 조건은 그 자리에서 값이 보이고, 옆의 × 로 하나씩 뺀다 */
export function FilterBar({ filters, onChange, themes }: FilterBarProps) {
  const set = (next: Filters) => onChange({ ...filters, ...next });
  const clear = (kind: FilterKind) =>
    onChange(Object.fromEntries(Object.entries(filters).filter(([key]) => !FILTERS[kind].keys.includes(key as never))));

  const chip = (kind: FilterKind) => (p: TriggerProps) => {
    const { label, plain } = FILTERS[kind];
    const text = filterText(kind, filters);
    return (
      <ChipButton
        {...p} selected={text !== null || undefined} className={text === null ? styles.idle : undefined}
        removeLabel={`${label} 조건 빼기`}
        onRemove={text === null ? undefined : () => {
          clear(kind);
          p.ref.current?.focus(); // 누른 × 가 사라지므로 초점을 옆으로 옮긴다
        }}
      >
        {text === null
          ? <>{label}<Icon name="chevron-down" size={14} /></>
          : <>{plain && <span className="sr-only">{label} </span>}{text}</>}
      </ChipButton>
    );
  };

  return (
    <div role="group" aria-label="조건" className={styles.bar}>
      <Icon name="filter" size={18} className={styles.icon} />
      <Menu
        label="시장" trigger={chip('market')}
        items={([['전체', undefined], ['코스피', 'KOSPI'], ['코스닥', 'KOSDAQ']] as const).map(([label, market]) => ({
          label, checked: filters.market === market, onSelect: () => set({ market }),
        }))}
      />
      <Menu
        label="테마" trigger={chip('theme')}
        items={[
          { label: '전체', checked: !filters.theme, onSelect: () => set({ theme: undefined }) },
          ...themes.map(({ name, change_pct }) => ({
            label: name, hint: pct(change_pct), checked: filters.theme === name, onSelect: () => set({ theme: name }),
          })),
        ]}
      />
      {(['change', 'value', 'price'] as const).map((kind) => (
        <Popover key={kind} label={`${FILTERS[kind].label} 조건`} trigger={chip(kind)}>
          {(close) => (
            <RangeForm
              kind={kind} filters={filters}
              onApply={(next) => {
                close();
                set(next);
              }}
            />
          )}
        </Popover>
      ))}
      <SavedChips filters={filters} onChange={onChange} />
    </div>
  );
}
