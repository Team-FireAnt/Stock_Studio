import { useState, type KeyboardEvent, type ReactNode } from 'react';
import type { Side } from '../../../api/types';
import { tickSize } from '../../../chart/scale';
import { num, won } from '../../../format';
import { SIDE } from '../../../parts/orders';
import { cx, Help, Icon, NumberField, Segmented } from '../../../ui';
import { clamp, stepFrom } from '../../../ui/number';
import {
  aimOf, awayText, isReached, outOfReach, sharesPaid, triggerOf, type Aim, type DayLimits, type PriceKind,
} from '../order';
import styles from './fields.module.css';

/** 주문 창의 한 줄. 이름은 왼쪽에, 입력 칸은 오른쪽에 둔다. 창이 아주 좁으면 이름이 위로 간다 */
export const Line = ({ label, children }: { label: ReactNode; children: ReactNode }) => (
  <div className={styles.line}>
    <div className={styles.label}>{label}</div>
    <div className={styles.controls}>{children}</div>
  </div>
);

/** 칸 아래의 조용한 설명 한 줄 */
export const Quiet = ({ children }: { children: ReactNode }) => <p className={styles.quiet}>{children}</p>;

interface StepFieldProps {
  label: string;
  /** 빈 칸에 초점을 옮길 때 찾는 이름 */
  name: string;
  unit: string;
  value: number | null;
  onChange: (value: number | null) => void;
  step: number | ((value: number) => number);
  /** 빈 칸에서 −, + 를 누르면 시작하는 값 */
  start: number;
  min?: number;
  max?: number;
  placeholder?: string;
  autoFocus?: boolean;
}

/** 숫자 칸과, 그 옆에 따로 놓인 −, + 버튼. 위아래 화살표로도 바뀐다. 낼 수 없는 값을 쳐도 여기서 고치지 않고 주문을 낼 때 살핀다 */
function StepField({ label, unit, value, onChange, step, start, min = 1, max, ...input }: StepFieldProps) {
  const move = (dir: 1 | -1) => onChange(clamp(stepFrom(value ?? start, dir, step, 0), min, max));
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
    e.preventDefault();
    move(e.key === 'ArrowUp' ? 1 : -1);
  };
  return (
    <div className={styles.step}>
      <NumberField
        {...input} label={label} hideLabel size="s" className={styles.number} unit={unit}
        value={value} onChange={onChange} min={min} max={max} asTyped onKeyDown={onKeyDown}
      />
      {/* 글자판으로는 화살표가 같은 일을 하므로 Tab 에서는 건너뛴다 */}
      <div className={styles.buttons}>
        <button
          type="button" tabIndex={-1} aria-label={`${label} 줄이기`} onClick={() => move(-1)}
          disabled={value !== null && value <= min}
        >
          <Icon name="minus" size={16} />
        </button>
        <button
          type="button" tabIndex={-1} aria-label={`${label} 늘리기`} onClick={() => move(1)}
          disabled={value !== null && max !== undefined && value >= max}
        >
          <Icon name="plus" size={16} />
        </button>
      </div>
    </div>
  );
}

interface PriceProps {
  value: number | null;
  onChange: (value: number | null) => void;
  /** 지금 가격 */
  now: number;
  limits: DayLimits;
  autoFocus?: boolean;
}

interface PriceFieldProps extends PriceProps {
  label: string;
  name: string;
  placeholder?: string;
}

/** 그날의 상한가와 하한가 사이에서 호가 단위로 움직이는 가격 칸 */
const PriceField = ({ value, onChange, now, limits, ...input }: PriceFieldProps) => (
  <StepField
    {...input} unit="원" value={value} onChange={onChange} step={tickSize} start={now}
    min={limits.lower ?? 1} max={limits.upper ?? undefined}
  />
);

/** 조건 가격. 오르기를 기다리는지 내리기를 기다리는지는 가격을 적을 때의 시세와 견주어 정한다 */
export function ConditionLine({ value, when, now, traded, children, ...rest }: PriceProps & {
  when: Aim['when'];
  /** 오늘 마지막으로 거래된 가격(tradedToday). 조건은 이것과만 견주고, now 는 −, + 버튼이 시작하는 값으로만 쓴다 */
  traded: number;
  children?: ReactNode;
}) {
  const aim = value === null ? null : aimOf(value, traded);
  const to = value === null ? null : triggerOf(value, when, traded);
  let words = '이 가격에 닿으면 주문해요';
  // 시세가 오갈 때 아래가 움직이지 않게 어느 말이든 한 줄로 적는다
  if (to && isReached(to, traded)) words = '이미 닿은 가격이라 바로 나가요';
  else if (aim) words = `지금보다 ${awayText(aim.away)} ${aim.when === 'above' ? '오르면' : '내리면'} 주문해요`;
  return (
    <Line label="조건 가격">
      <PriceField {...rest} label="조건 가격" name="trigger" placeholder="가격 입력" value={value} now={now} />
      <p className={styles.aim}>{words}</p>
      {children}
    </Line>
  );
}

const KINDS: { value: PriceKind; label: string }[] = [
  { value: 'limit', label: '지정가' }, { value: 'market', label: '시장가' },
];
const HOW: Record<Side, string> = {
  buy: '지정가는 이 가격 이하로만 사고 15:20까지 기다려요. 시장가는 지금 가격보다 1% 비싼 데까지 바로 사요.',
  sell: '지정가는 이 가격 이상으로만 팔고 15:20까지 기다려요. 시장가는 지금 가격보다 1% 싼 데까지 바로 팔아요.',
};

const LATE: Record<Side, string> = {
  buy: '조건이 맞아도 이 가격까지 내리지 않으면 사지 못해요. 바로 사려면 시장가로 내세요.',
  sell: '조건이 맞아도 이 가격까지 오르지 않으면 팔리지 않아요. 바로 팔려면 시장가로 내세요.',
};

/** 지정가와 시장가, 그리고 지정가일 때의 가격 */
export function PriceLine({ side, kind, onKind, trigger, ...price }: PriceProps & {
  side: Side;
  kind: PriceKind;
  onKind: (kind: PriceKind) => void;
  /** 조건을 기다릴 주문이면 그 조건 가격 */
  trigger: number | null;
}) {
  const label = `${SIDE[side]} 가격`;
  const late = kind === 'limit' && !!trigger && !!price.value && outOfReach(side, trigger, price.value, price.limits);
  return (
    <Line label={<Help plain text={HOW[side]}>{label}</Help>}>
      <Segmented label={`${label}을 정하는 방법`} size="s" wide options={KINDS} value={kind} onChange={onKind} />
      {kind === 'limit'
        ? <PriceField {...price} label={label} name="price" />
        : <p className={styles.market}>{`최대 1% ${side === 'buy' ? '비싸게' : '싸게'} 체결돼요`}</p>}
      {late && <p role="status" className={styles.late}>{LATE[side]}</p>}
    </Line>
  );
}

const PARTS = [0.1, 0.25, 0.5, 1];

export interface QuantityLineProps {
  value: number | null;
  onChange: (value: number | null) => void;
  /** 가장 많이 낼 수 있는 수량. 아직 모르면 undefined */
  most?: number;
  min?: number;
}

export const QuantityField = ({ most, min, ...field }: QuantityLineProps) => (
  <StepField
    {...field} label="수량" name="quantity" unit="주" step={1} start={0} min={min}
    placeholder={most === undefined ? '수량 입력' : `최대 ${num(most)}주 가능`}
  />
);

/** 수량. 낼 수 있는 만큼에서 몇 퍼센트인지로도 고른다 */
export const QuantityLine = ({ most, onChange, ...rest }: QuantityLineProps) => (
  <Line label="수량">
    <QuantityField {...rest} most={most} onChange={onChange} />
    <div className={styles.parts}>
      {PARTS.map((part) => (
        <button
          key={part} type="button" disabled={!most}
          onClick={() => onChange(Math.max(1, Math.floor((most ?? 0) * part)))}
        >
          {part === 1 ? '최대' : `${part * 100}%`}
        </button>
      ))}
    </div>
  </Line>
);

interface TotalLineProps {
  /** 한 주를 얼마로 셈하는지 */
  price: number;
  quantity: number | null;
  onQuantity: (quantity: number | null) => void;
  /** 지금 가격으로 어림한 금액인지 */
  rough: boolean;
  /** 금액을 치지 않을 때 칸 아래에 적는 말 */
  children: ReactNode;
}

/** 총 주문 금액. 금액을 치면 그 돈으로 살 수 있는 만큼 수량을 정한다 */
export function TotalLine({ price, quantity, onQuantity, rough, children }: TotalLineProps) {
  // 치는 동안에는 친 금액을 그대로 둔다. 수량이 다른 데서 바뀌었거나 칸을 떠나면 가격 × 수량으로 돌아간다
  const [typed, setTyped] = useState<{ amount: number | null; shares: number | null } | null>(null);
  const typing = typed !== null && typed.shares === quantity;
  const type = (amount: number | null) => {
    const shares = amount === null ? null : sharesPaid(amount, price);
    setTyped({ amount, shares });
    onQuantity(shares);
  };
  return (
    <Line label={<>총 주문 금액{rough && <small>예상</small>}</>}>
      <NumberField
        label={rough ? '예상 총 주문 금액' : '총 주문 금액'} hideLabel size="s" className={styles.number} unit="원"
        placeholder="금액 입력" disabled={!price} min={0}
        value={typing ? typed.amount : quantity && price * quantity} onChange={type} onBlur={() => setTyped(null)}
        hint={typing && typed.amount ? (
          typed.shares ? `${num(typed.shares)}주, ${won(typed.shares * price)}어치예요` : `한 주 값 ${won(price)}보다 적어요`
        ) : children}
      />
    </Line>
  );
}

/** 이름과 값이 양끝에 놓이는 줄들 */
export const Facts = ({ className, children }: { className?: string; children: ReactNode }) => (
  <dl className={cx(styles.facts, className)}>{children}</dl>
);
