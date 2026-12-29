import { useEffect, useState, type FormEvent } from 'react';
import { stocksOf, trades, usesLeader } from '../../api/compile';
import { kindWord, type LiveKind } from '../../api/liveStrategy';
import type { Strategy } from '../../api/types';
import { PAPER_NOTE, whyOff } from '../../parts/lamps';
import { isOn, live, type LiveBoard } from '../../state/liveStrategies';
import { pickStock } from '../../state/search';
import { useStatus } from '../../state/status';
import { useStore } from '../../state/store';
import { livePath } from '../../state/switching';
import { Button, ButtonLink, ChipButton, Field, NumberField } from '../../ui';
import { readable } from '../../ui/number';
import { CASH, FEE, MOST_STOCKS, TAX } from '../backtests/settings';
import s from './StartForm.module.css';
import { startRequestOf, startSettings, startTroubleOf, USUAL, type StartSettings } from './startSettings';
import { openedFile } from './strategies';

export interface StartFormProps {
  row: Strategy;
  /** 서버에 켜져 있는 것. 같은 종류가 켜져 있으면 켤 수 없다 */
  entries: NonNullable<LiveBoard['entries']>;
  onStarted: () => void;
}

/** 전략을 켜기 전에 적는 것: 어느 종목을, 얼마로, 수수료와 세금은 얼마로. 백테스트의 설정에서 기간만 뺀 것이다 */
export function StartForm({ row, entries, onStarted }: StartFormProps) {
  const saved = useStore(startSettings)[row.id];
  const [typed, setTyped] = useState<StartSettings | null>(null);
  const settings = typed ?? saved ?? USUAL;
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState('');
  const phase = useStatus()?.phase;
  const set = (patch: Partial<StartSettings>) => {
    setFailed('');
    setTyped({ ...settings, ...patch });
  };

  const source = openedFile(row.id)?.source ?? row.source;
  const kind: LiveKind = trades(source) ? 'trade' : 'chart';
  const needsLeader = usesLeader(source);
  const names = useNames([...settings.symbols, ...(settings.leader ? [settings.leader] : [])]);
  const trouble = startTroubleOf(settings, needsLeader);
  const shown = (key: keyof StartSettings) => (tried ? trouble[key] : undefined);
  const why = whyOff(row);
  const taken = entries.find((e) => e.kind === kind && isOn(e));

  async function start(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.keys(trouble).length > 0) return;
    setBusy(true);
    setFailed('');
    try {
      const file = openedFile(row.id);
      // 저장하지 않고 켜면 보이는 것과 다른 코드가 돈다
      if (file && !(await file.save())) throw new Error('고친 코드를 저장하지 못해서 켜지 않았어요. 먼저 저장해 주세요.');
      await live.start(startRequestOf(settings, file?.source ?? row.source, needsLeader), { id: row.id, name: row.name });
      startSettings.set((all) => ({ ...all, [row.id]: settings }));
      onStarted();
    } catch (error) {
      setFailed(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  async function add() {
    const picked = await pickStock(kind === 'trade' ? '사고팔 종목' : '차트에 볼 종목');
    if (picked && !settings.symbols.includes(picked.symbol)) set({ symbols: [...settings.symbols, picked.symbol] });
  }
  async function lead() {
    const picked = await pickStock('기준 종목');
    if (picked) set({ leader: picked.symbol });
  }

  return (
    <form className={s.form} onSubmit={start} noValidate>
      <div className={s.head}>
        <h3>모의투자로 켜기</h3>
        <p>
          {kind === 'trade'
            ? '켜 두면 끝난 1분봉마다 조건을 보고, 맞으면 다음 봉의 시가에 모의로 사고팔아요. 켠 뒤부터만 사고팔아요.'
            : '사고파는 조건이 없는 코드예요. 켜 두면 차트 표시와 알림만 해요.'}
          {phase && phase !== 'regular' && ' 지금은 정규장 시간이 아니라서, 켜 두어도 새 봉이 나올 때까지 결과가 없어요.'}
        </p>
      </div>

      {taken && (
        <p role="status" className={s.taken}>
          <span>이미 켜져 있는 {kindWord(kind)}이 있어요{taken.owner ? ` (${taken.owner.name})` : ''}. {kindWord(kind)}은 하나만 켤 수 있어서, 먼저 꺼 주세요.</span>
          <ButtonLink size="s" to={taken.owner && taken.owner.id !== row.id ? livePath(taken.owner.id) : `/runs/${kind}`}>켜 둔 것 보기</ButtonLink>
        </p>
      )}

      <Field
        label={kind === 'trade' ? '사고팔 종목' : '차트에 볼 종목'} error={shown('symbols')}
        hint={`코드에는 종목이 적혀 있지 않아서 여기서 골라요. ${MOST_STOCKS}개까지 고를 수 있어요.`}
      >
        {({ className: _, ...control }) => (
          <div className={s.picked}>
            {settings.symbols.map((symbol) => (
              <ChipButton
                key={symbol} removeLabel={`${names.get(symbol) ?? symbol} 빼기`}
                onRemove={() => set({ symbols: settings.symbols.filter((x) => x !== symbol) })}
              >
                {names.get(symbol) ?? symbol}
              </ChipButton>
            ))}
            {settings.symbols.length < MOST_STOCKS && <Button size="s" icon="plus" {...control} onClick={add}>종목 더하기</Button>}
          </div>
        )}
      </Field>

      {needsLeader && (
        <Field label="기준 종목" error={shown('leader')} hint="코드의 leader 가 가리키는 회사예요. 이 종목의 값으로 조건을 봐요.">
          {({ className: _, ...control }) => (
            <Button wide {...control} onClick={lead}>
              {settings.leader ? (names.get(settings.leader) ?? settings.leader) : '종목 고르기'}
            </Button>
          )}
        </Field>
      )}

      <div className={s.money}>
        <NumberField
          label="시작 금액" unit="원" value={settings.cash} onChange={(cash) => set({ cash })} error={shown('cash')}
          min={CASH.min} max={CASH.max}
          hint={kind === 'chart' ? '사고팔지 않아서 쓰이지 않지만, 서버가 받는 값이라 함께 보내요.' : settings.cash !== null && `${readable(settings.cash)}원. 모든 종목을 이 돈으로 사요.`}
        />
        <NumberField
          label="수수료" unit="%" value={settings.fee} onChange={(fee) => set({ fee })} error={shown('fee')}
          min={FEE.min} max={FEE.max} digits={3} hint="사고팔 때 각각"
        />
        <NumberField
          label="세금" unit="%" value={settings.tax} onChange={(tax) => set({ tax })} error={shown('tax')}
          min={TAX.min} max={TAX.max} digits={3} hint="팔 때만"
        />
      </div>

      <div>
        <Button type="submit" kind="primary" size="l" wide busy={busy} disabled={why !== null || taken !== undefined}>
          모의투자로 켜기
        </Button>
        {why && <p role="alert" className={s.failed}>{why}. 전략을 먼저 채우거나 고치면 켤 수 있어요.</p>}
        {failed && <p role="alert" className={s.failed}>{failed}</p>}
      </div>
      <p className={s.note}>
        {PAPER_NOTE} 켜 둔 전략과 결과는 시세 서버가 켜져 있는 동안만 남아요. 서버가 다시 켜지면 여기서 다시 켜야 해요.
      </p>
    </form>
  );
}

/** 종목 코드의 이름. 읽는 동안에는 비어 있다 */
function useNames(codes: readonly string[]): Map<string, string> {
  const key = codes.join(',');
  const [names, setNames] = useState(new Map<string, string>());
  useEffect(() => {
    let left = false;
    void stocksOf(key ? key.split(',') : []).then((list) => !left && setNames(new Map(list.map((x) => [x.symbol, x.name]))));
    return () => void (left = true);
  }, [key]);
  return names;
}
