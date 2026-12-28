import { useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { useApi } from '../api/client';
import type { SearchItem, Theme } from '../api/types';
import { useStockSearch } from '../state/stockSearch';
import { Button, ErrorBox, Icon, NumberField, TextField } from '../ui';
import {
  canBeNegative, COLORS, digitsOf, isNumber, LABELS, NUMBERS, readNumber, readWord, writeNumber, writeWord,
  type ChipKind, type NumberKind, type Place, type WordKind, type Written,
} from './chips';
import styles from './ChipEditor.module.css';
import { Picker, type PickerOption } from './Picker';

interface Props<K extends ChipKind = ChipKind> {
  kind: K;
  /** 지금 코드에 있는 글자. "30000KRW" */
  source: string;
  place: Place;
  /** 코드에 바로 넣을 수 있는 글자를 준다 */
  onSave: (source: string) => void;
}

/** 카드의 값 하나를 고치는 판. 값의 종류에 맞는 칸을 보여 준다 */
export function ChipEditor({ kind, ...rest }: Props) {
  if (isNumber(kind)) return <NumberEditor kind={kind} {...rest} />;
  if (kind === 'stock') return <StockEditor kind={kind} {...rest} />;
  if (kind === 'theme') return <ThemeEditor kind={kind} {...rest} />;
  if (kind === 'color') return <ColorEditor kind={kind} {...rest} />;
  return <WordEditor kind={kind} {...rest} />;
}

function NumberEditor({ kind, source, place, onSave }: Props<NumberKind>) {
  const [value, setValue] = useState(() => readNumber(kind, source));
  const { unit, step } = NUMBERS[kind];
  return (
    <Form written={writeNumber(kind, value, place)} onSave={onSave}>
      {(error) => (
        <NumberField
          label={LABELS[kind]} value={value} onChange={setValue} min={canBeNegative(kind, place) ? undefined : 0}
          digits={digitsOf(kind, place)} {...{ unit, step, error }}
          quick={kind === 'krw' ? [10_000, 100_000, 1_000_000] : undefined}
        />
      )}
    </Form>
  );
}

function WordEditor({ kind, source, onSave }: Props<WordKind>) {
  const [word, setWord] = useState(() => readWord(kind, source) ?? '');
  return (
    <Form written={writeWord(kind, word)} onSave={onSave}>
      {(error) => (
        <TextField
          label={LABELS[kind]} value={word} onChange={setWord} error={error}
          {...(kind === 'time' && { inputMode: 'numeric', hint: '24시간으로 적어요. 오후 2시 반은 14:30' })}
        />
      )}
    </Form>
  );
}

interface FormProps {
  written: Written;
  onSave: (source: string) => void;
  children: (error: string | undefined) => ReactNode;
}

/** 칸 하나와 저장 버튼. 쓸 수 없는 값은 저장하려고 할 때부터 까닭을 보여 준다 */
function Form({ written, onSave, children }: FormProps) {
  const [tried, setTried] = useState(false);
  function save(e: FormEvent) {
    e.preventDefault();
    if (written.source === undefined) setTried(true);
    else onSave(written.source);
  }
  return (
    <form className={styles.form} onSubmit={save} noValidate>
      {children(tried ? written.problem : undefined)}
      <Button type="submit" kind="primary" wide>
        저장
      </Button>
    </form>
  );
}

function ColorEditor({ source, onSave }: Props<'color'>) {
  return (
    <div role="group" aria-label={LABELS.color} className={styles.colors}>
      {Object.entries(COLORS).map(([name, korean]) => (
        <button key={name} type="button" aria-pressed={name === source} onClick={() => onSave(name)}>
          <span className={styles.swatch} style={{ background: `var(--c-${name})` }}>
            {name === source && <Icon name="check" size={16} />}
          </span>
          {korean}
        </button>
      ))}
    </div>
  );
}

const toOption = ({ name, symbol, has_data }: SearchItem): PickerOption => ({
  value: name, label: name, detail: has_data ? symbol : '시세가 없는 종목', disabled: !has_data,
});

function StockEditor({ kind, source, onSave }: Props<'stock'>) {
  const [text, setText] = useState('');
  const { q, items, error, retry } = useStockSearch(text.trim());
  const ready = q === text.trim();
  const options = useMemo(() => items.map(toOption), [items]);
  return (
    <Picker
      label="종목 찾기" placeholder="종목 이름이나 코드" text={text} onText={setText} options={options} ready={ready}
      current={readWord(kind, source)} onPick={(name) => onSave(writeWord(kind, name).source!)}
    >
      {error ? (
        <ErrorBox error={error} onRetry={retry} />
      ) : (
        !options.length && (
          <p className={styles.note}>{q && ready ? '찾는 종목이 없어요.' : '초성으로도 찾을 수 있어요. 예: ㅅㅅㅈㅈ'}</p>
        )
      )}
    </Picker>
  );
}

const plain = (text: string) => text.replace(/\s/g, '').toLowerCase();

function ThemeEditor({ kind, source, onSave }: Props<'theme'>) {
  const [text, setText] = useState('');
  const themes = useApi<Theme[]>('/themes');
  const options = useMemo(() => {
    const found = (themes.data ?? []).filter((t) => plain(t.name).includes(plain(text)));
    return found.map(({ name, total }) => ({ value: name, label: name, detail: `${total}종목` }));
  }, [themes.data, text]);
  return (
    <Picker
      label="테마 찾기" placeholder="테마 이름" text={text} onText={setText} options={options}
      ready={themes.data !== undefined} current={readWord(kind, source)} onPick={(name) => onSave(writeWord(kind, name).source!)}
    >
      {themes.error ? (
        <ErrorBox error={themes.error} onRetry={themes.reload} />
      ) : (
        !options.length && <p className={styles.note}>{themes.data ? '찾는 테마가 없어요.' : '테마를 불러오고 있어요.'}</p>
      )}
    </Picker>
  );
}
