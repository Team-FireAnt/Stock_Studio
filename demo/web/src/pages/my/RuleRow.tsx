import { useRef, useState, type SyntheticEvent } from 'react';
import { api } from '../../api/client';
import type { Constitution } from '../../api/types';
import { longDay } from '../../format';
import { toast } from '../../state/toast';
import { Button, Icon, Meter, NumberField } from '../../ui';
import { readable } from '../../ui/number';
import styles from './RuleRow.module.css';
import { amount, atOnce, said, takesEffect, toneOf, USED, type Rule } from './rules';
import { useAction } from './useAction';

export interface RuleRowProps {
  rule: Rule;
  /** 기다리는 값이 적용되는 날. 기다리는 값이 하나도 없으면 null */
  from: string | null;
  onSaved: (next: Constitution) => void;
}

/** 한도 하나: 지금 값, 닿으면 일어나는 일, 오늘 쓴 양, 다음 거래일에 바뀔 값 */
export function RuleRow({ rule, from, onSaved }: RuleRowProps) {
  const [editing, setEditing] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const { busy, error, run } = useAction();
  const { label, effect, value, pending, used } = rule;
  const save = (next: number) =>
    run(async () => {
      const law = await api.put<Constitution>('/constitution', { [rule.id]: next });
      onSaved(law);
      const waits = law.rules.find((r) => r.id === rule.id)?.pending;
      toast({
        level: 'good',
        text: waits != null ? `${label}: ${longDay(law.pending_from!)}부터 ${said(rule, waits, '이/가')} 돼요`
          : pending !== null && next === value ? `${label}: 지금 값을 그대로 써요`
          : `${label}: 지금부터 ${said(rule, next, '이에요/예요')}`,
      });
    });

  /** 입력 칸이나 취소 버튼이 사라지면 키보드 초점이 갈 곳을 잃으므로 바꾸기 버튼으로 돌려준다 */
  const close = () => {
    setEditing(false);
    opener.current?.focus();
  };

  return (
    <li className={styles.rule}>
      <div className={styles.main}>
        <h3>{label}</h3>
        <p className={styles.value}>{amount(rule, value)}</p>
        <p className={styles.effect}>{effect}</p>
      </div>
      {used !== null && (
        <Meter
          className={styles.meter} label={USED[rule.id] ?? ''} value={used} max={value} tone={toneOf(used, value)}
          text={`${amount(rule, used)} / ${amount(rule, value)}`}
        />
      )}
      <Button
        ref={opener} size="s" className={styles.edit} aria-label={`${label} 바꾸기`} aria-expanded={editing}
        onClick={() => setEditing(!editing)}
      >
        바꾸기
      </Button>
      {pending !== null && from !== null && (
        <p className={styles.pending}>
          <Icon name="clock" size={18} />
          <span>{longDay(from)}부터 <b>{said(rule, pending, '이/가')}</b> 돼요.</span>
          <Button size="s" kind="quiet" busy={busy && !editing} onClick={async () => (await save(value)) && close()}>취소하기</Button>
        </p>
      )}
      {editing && (
        <Form
          rule={rule} from={from} busy={busy} error={error} onClose={close}
          onSave={async (next) => (await save(next)) && close()}
        />
      )}
    </li>
  );
}

const STEP: Record<Rule['id'], number> = {
  daily_buy_limit: 100_000, daily_loss_limit: 10_000, max_order_amount: 100_000, max_weight_pct: 1, repeat_window_min: 1,
};

/** 이름만으로는 무엇을 세는지 알 수 없는 규칙에 덧붙이는 말 */
const COUNTS: Partial<Record<Rule['id'], string>> = { daily_buy_limit: '산 금액만 셈해요' };

interface FormProps extends Pick<RuleRowProps, 'rule' | 'from'> {
  busy: boolean;
  error: string | null;
  onSave: (next: number) => void;
  onClose: () => void;
}

/** 새 값을 적는 칸. 저장하기 전에 언제부터 적용되는지 알려 준다 */
function Form({ rule, from, busy, error, onSave, onClose }: FormProps) {
  const [next, setNext] = useState<number | null>(rule.value);
  const [asked, setAsked] = useState<number | null>(null); // 저장하려던 값. 고치기 시작하면 그 값의 오류를 지운다
  const when = next === null ? 'same' : takesEffect(rule, next);
  const day = from ? longDay(from) : '다음 거래일';
  const soon = next === null ? null : atOnce(rule, next);
  const hints = [rule.unit === '원' && next !== null && next >= 10_000 && `${readable(next)}원`, COUNTS[rule.id]].filter(Boolean);
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (next === null) return;
    setAsked(next);
    onSave(next);
  };
  return (
    <form className={styles.form} onSubmit={submit} onKeyDown={(e) => e.key === 'Escape' && onClose()}>
      <NumberField
        autoFocus label={`새 ${rule.label}`} hideLabel unit={rule.unit} value={next} onChange={setNext} min={0}
        step={STEP[rule.id]} digits={rule.unit === '%' ? 1 : 0} error={next === asked ? error : null} className={styles.field}
        onFocus={(e) => e.currentTarget.select()}
        hint={hints.join(' · ')}
      />
      <div className={styles.buttons}>
        <Button type="submit" kind="primary" busy={busy} disabled={next === null || (when === 'same' && rule.pending === null)}>
          {when === 'later' ? `${day}부터 적용하기` : when === 'now' ? '바로 적용하기' : '지금 값 그대로 쓰기'}
        </Button>
        <Button kind="quiet" onClick={onClose}>닫기</Button>
      </div>
      <p className={styles.when} aria-live="polite">
        {when === 'later' && `지금보다 느슨해요. ${day} 전까지는 ${said(rule, rule.value, '을/를')} 지켜요.`}
        {when === 'now' && `지금보다 엄격해서 저장하면 바로 지켜요.${soon ? ` 이미 넘어서 ${soon}` : ''}`}
        {when === 'same' && next !== null && (rule.pending === null ? '지금 적용되는 값이에요.' : `${said(rule, rule.pending, '으로/로')} 바꾸려던 것을 취소해요.`)}
      </p>
    </form>
  );
}
