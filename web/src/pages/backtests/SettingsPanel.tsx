import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import { api, ApiError } from '../../api/client';
import { stocksOf, usesLeader } from '../../api/compile';
import type { Backtest, Strategy } from '../../api/types';
import { longDay } from '../../format';
import { pickStock } from '../../state/search';
import type { useStrategyList } from '../../state/strategies';
import { Button, ButtonLink, ChipButton, Empty, Field, Loaded, NumberField, Panel, Select, Skeleton } from '../../ui';
import { readable } from '../../ui/number';
import { CASH, daysIn, FEE, MOST_STOCKS, TAX, quickOf, quickRange, quicksFor, requestOf, troubleOf, type Settings } from './settings';
import s from './SettingsPanel.module.css';

export interface SettingsPanelProps {
  strategies: ReturnType<typeof useStrategyList>;
  /** 시세가 저장된 날. 아직 모르면 undefined */
  days: readonly string[] | undefined;
  settings: Settings;
  onChange: (next: Settings) => void;
  /** 지금 보고 있는 백테스트가 아직 도는 중인지 */
  running: boolean;
  onStarted: (backtest: Backtest) => void;
}

/** 무엇을 어떤 조건으로 돌릴지 */
export function SettingsPanel({ strategies, days, ...rest }: SettingsPanelProps) {
  return (
    <Panel title="설정" className={s.panel}>
      <Loaded from={strategies} skeleton={<Waiting />}>
        {(list) =>
          list.length === 0 ? (
            <Empty
              title="아직 전략이 없어요" text="전략을 만들면 지난 시세로 돌려 볼 수 있어요."
              action={<ButtonLink to="/strategies" kind="primary">전략 만들기</ButtonLink>}
            />
          ) : days ? (
            <Form strategies={list} days={days} {...rest} />
          ) : (
            <Waiting />
          )
        }
      </Loaded>
    </Panel>
  );
}

const Waiting = () => (
  <div className={s.form} aria-hidden>
    {[86, 104, 86, 48].map((height, i) => <Skeleton key={i} height={height} />)}
  </div>
);

interface FormProps extends Omit<SettingsPanelProps, 'strategies' | 'days'> {
  strategies: readonly Strategy[];
  days: readonly string[];
}

function Form({ strategies, days, settings, onChange, running, onStarted }: FormProps) {
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState('');
  const set = (patch: Partial<Settings>) => {
    setFailed('');
    onChange({ ...settings, ...patch });
  };

  const strategy = strategies.find((x) => x.id === settings.strategy);
  const needsLeader = strategy ? usesLeader(strategy.source) : false;
  const names = useNames([...settings.symbols, ...(settings.leader ? [settings.leader] : [])]);

  const trouble = troubleOf(settings, strategy, needsLeader);
  const shown = (key: keyof Settings) => (tried ? trouble[key] : undefined);
  const quick = quickOf(days, settings);
  const quicks = quicksFor(days);
  const none = days.length === 0;

  async function start(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.keys(trouble).length > 0) return;
    setBusy(true);
    setFailed('');
    try {
      onStarted(await api.post<Backtest>('/backtests', requestOf(settings, needsLeader)));
      setTried(false);
    } catch (error) {
      setFailed(error instanceof ApiError ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  async function add() {
    const picked = await pickStock('사고팔 종목');
    if (picked && !settings.symbols.includes(picked.symbol)) set({ symbols: [...settings.symbols, picked.symbol] });
  }
  async function lead() {
    const picked = await pickStock('기준 종목');
    if (picked) set({ leader: picked.symbol });
  }

  return (
    <form className={s.form} onSubmit={start} noValidate>
      <div className={s.strategy}>
        <Select
          label="전략" value={strategy ? String(strategy.id) : ''} error={trouble.strategy}
          onChange={(id) => set({ strategy: Number(id) })}
          options={[
            ...(strategy ? [] : [{ value: '', label: '전략 고르기' }]), // 지난 백테스트의 전략을 그 뒤에 지웠을 때
            ...strategies.map((x) => ({ value: String(x.id), label: `${x.name}${limitOf(x)}` })),
          ]}
        />
        {strategy && <Link to={`/strategies/${strategy.id}`} className={s.open}>전략 열기</Link>}
      </div>

      <Field
        label="사고팔 종목" error={shown('symbols')}
        hint={`코드에는 종목이 적혀 있지 않아서 여기서 골라요. ${MOST_STOCKS}개까지 한 계좌의 돈으로 사고팔아요.`}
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

      <fieldset className={s.period}>
        <legend>기간</legend>
        {!trouble.from && !none && <p className={s.count}>거래일 {daysIn(days, settings)}일</p>}
        {quicks.length > 0 && (
          <div className={s.quick}>
            {quicks.map(({ value, label }) => (
              <ChipButton key={value} selected={quick === value} onClick={() => set(quickRange(days, value))}>
                {label}
              </ChipButton>
            ))}
          </div>
        )}
        {none ? <p>아직 정규장의 시세가 없어요. 첫 1분봉이 끝나는 09:01부터 고를 수 있어요.</p> : (
          <div className={s.range}>
            <Select
              label="첫날" hideLabel size="s" value={settings.from}
              onChange={(from) => set({ from, to: settings.to < from ? from : settings.to })}
              options={days.map((day) => ({ value: day, label: dayLabel(day) }))}
            />
            <span aria-hidden>~</span>
            <Select
              label="마지막 날" hideLabel size="s" value={settings.to} onChange={(to) => set({ to })}
              options={days.filter((day) => day >= settings.from).map((day) => ({ value: day, label: dayLabel(day) }))}
            />
          </div>
        )}
        {trouble.from && !none && <p role="alert" className={s.failed}>{trouble.from}</p>}
      </fieldset>

      <div className={s.money}>
        <NumberField
          label="시작 금액" unit="원" value={settings.cash} onChange={(cash) => set({ cash })} error={shown('cash')}
          min={CASH.min} max={CASH.max} hint={settings.cash !== null && `${readable(settings.cash)}원`}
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
        <Button type="submit" kind="primary" size="l" wide busy={busy || running} disabled={none}>
          {running ? '돌리고 있어요' : '백테스트 실행'}
        </Button>
        {failed && <p role="alert" className={s.failed}>{failed}</p>}
      </div>
    </form>
  );
}

/** 돌릴 수 없는 전략이면 고르기 전에 알 수 있게 이름 뒤에 붙인다 */
const limitOf = ({ chart_only, ok }: Strategy) => (chart_only ? ' (매매 없음)' : ok ? '' : ' (고칠 곳 있음)');

/** "11-25 (수)" */
const dayLabel = (day: string) => `${day.slice(5)} ${longDay(day).split(' ').at(-1)}`;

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
