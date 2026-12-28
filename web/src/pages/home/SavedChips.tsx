import { useState } from 'react';
import { useStore } from '../../state/store';
import { toast } from '../../state/toast';
import { Button, ChipButton, Dialog, Popover, TextField } from '../../ui';
import { dropFilters, savedFilters, saveFilters, type SavedFilters } from './saved';
import styles from './SavedChips.module.css';
import { describeFilters, sameFilters, type Filters } from './view';

interface SavedChipsProps {
  filters: Filters;
  onChange: (next: Filters) => void;
}

/** 이름을 붙여 둔 조건들과, 지금 조건을 저장하는 버튼 */
export function SavedChips({ filters, onChange }: SavedChipsProps) {
  const saved = useStore(savedFilters);
  const [dropping, setDropping] = useState<SavedFilters | null>(null);
  const count = Object.keys(filters).length;
  const known = saved.some((s) => sameFilters(s.filters, filters));
  return (
    <>
      {saved.length > 0 && (
        <div role="group" aria-label="저장한 조건" className={styles.saved}>
          {saved.map((s) => {
            const on = sameFilters(s.filters, filters);
            return (
              <ChipButton
                key={s.name} selected={on} data-tip={describeFilters(s.filters)}
                onClick={() => onChange(on ? {} : s.filters)}
                onRemove={() => setDropping(s)} removeLabel={`저장한 조건 ${s.name} 지우기`}
              >
                {s.name}
              </ChipButton>
            );
          })}
        </div>
      )}
      {count > 0 && (
        <div className={styles.actions}>
          {!known && (
            <Popover
              label="조건 저장" trigger={(p) => <Button {...p} kind="quiet" size="s">조건 저장</Button>}
              firstFocus={(panel) => panel.querySelector('input')}
            >
              {(close) => <SaveForm filters={filters} taken={saved.map((s) => s.name)} onDone={close} />}
            </Popover>
          )}
          <Button kind="quiet" size="s" onClick={() => onChange({})}>조건 모두 빼기</Button>
        </div>
      )}
      <Dialog
        open={dropping !== null} onClose={() => setDropping(null)} size="s" title="저장한 조건을 지울까요?"
        footer={
          <>
            <Button onClick={() => setDropping(null)}>그대로 두기</Button>
            <Button
              kind="danger"
              onClick={() => {
                dropFilters(dropping!.name);
                setDropping(null);
                toast('저장한 조건을 지웠어요');
              }}
            >
              지우기
            </Button>
          </>
        }
      >
        {dropping && <p>이 브라우저에 저장한 &lsquo;{dropping.name}&rsquo;({describeFilters(dropping.filters)})이 사라져요.</p>}
      </Dialog>
    </>
  );
}

const LONGEST = 24;

function SaveForm({ filters, taken, onDone }: { filters: Filters; taken: string[]; onDone: () => void }) {
  const [name, setName] = useState(() => {
    const plain = describeFilters(filters);
    return plain.length > LONGEST ? '' : plain;
  });
  const wanted = name.trim();
  const twice = taken.includes(wanted);
  return (
    <form
      className={styles.form}
      onSubmit={(e) => {
        e.preventDefault();
        if (!wanted || twice) return;
        onDone();
        saveFilters({ name: wanted, filters });
        toast('조건을 저장했어요');
      }}
    >
      <TextField
        label="조건 이름" maxLength={LONGEST} value={name} onChange={setName}
        onFocus={(e) => e.target.select()}
        error={twice ? '같은 이름이 있어요. 다른 이름을 적어 주세요.' : null}
        hint="이 브라우저에만 남아요"
      />
      <Button type="submit" kind="primary" disabled={!wanted || twice}>저장</Button>
    </form>
  );
}
