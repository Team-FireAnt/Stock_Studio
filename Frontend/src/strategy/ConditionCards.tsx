import { useEffect, useMemo, useRef, useState } from "react";
import { conditionReader } from "@/alchemy/conditions";
import { plainSentence, sentenceOf } from "@/alchemy/sentence";
import { classes } from "@/components/ui";
import { withUnit } from "@/lib/format";
import type { CardValue, ConditionCard, ConditionValue } from "@/lib/types";

// 규칙을 조건 카드로 보여 준다. 값을 누르면 그 자리에서 고친다(FE-STRAT-09).

const GROUPS = [
  { kind: "buy", title: "사는 조건", tone: "up" },
  { kind: "sell", title: "파는 조건", tone: "down" },
  { kind: "stop_loss", title: "손절", tone: "" },
] as const;

export function ConditionCards({ cards, source, values, onEdit }: {
  cards: ConditionCard[];
  /** 카드를 만든 코드. */
  source: string;
  /** 마지막 봉에서 조건이 맞았는지. 있으면 카드에 함께 보여 준다. */
  values?: ConditionValue[];
  /** 없으면 읽기만 한다. */
  onEdit?: (value: CardValue, text: string) => void;
}) {
  const read = useMemo(() => conditionReader(source), [source]);
  const valueOf = (card: ConditionCard) => (card.kind === "stop_loss" ? undefined : values?.find((item) => read(item.text) === read(card.text)));
  return (
    <div className="condition-cards">
      {GROUPS.map((group) => {
        const mine = cards.filter((card) => card.kind === group.kind);
        if (mine.length === 0) return null;
        return (
          <section key={group.kind}>
            <h3 className={group.tone}>{group.title}</h3>
            <ul>
              {mine.map((card, index) => <Card key={`${card.text}:${index}`} card={card} value={valueOf(card)} onEdit={onEdit} />)}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function Card({ card, value, onEdit }: { card: ConditionCard; value?: ConditionValue; onEdit?: (value: CardValue, text: string) => void }) {
  return (
    <li className="condition-card" title={card.kind === "stop_loss" ? undefined : card.text}>
      <p aria-label={plainSentence(card)}>
        {sentenceOf(card).map((piece, index) => (
          typeof piece === "string" ? <span key={index}>{piece}</span> : <EditableValue key={index} value={card.values[piece.value]} onEdit={onEdit} />
        ))}
      </p>
      {value && (
        <small className="condition-now">
          <span className={classes("lamp", value.passed === true && "on")} />
          {value.passed === null ? "마지막 봉에는 값이 없어요" : `마지막 봉에서는 ${value.passed ? "맞아요" : "아니에요"}`}
          {value.left !== null && value.right !== null && <span className="muted">{withUnit(value.left, value.unit)} · {withUnit(value.right, value.unit)}</span>}
        </small>
      )}
    </li>
  );
}

const UNIT_LABEL: Record<string, string> = { m: "분", KRW: "원", shares: "주" };
const NUMBER = /^\d{1,13}(?:\.\d{1,6})?$/;

function EditableValue({ value, onEdit }: { value: CardValue; onEdit?: (value: CardValue, text: string) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const unit = UNIT_LABEL[value.unit] ?? value.unit;
  const editing = draft !== null;
  useEffect(() => {
    if (editing) input.current?.select();
  }, [editing]);
  if (!onEdit) return <b className="condition-value">{value.text}{unit}</b>;
  const commit = () => {
    const next = draft?.trim().replace(/^0+(?=\d)/, "") ?? "";
    setDraft(null);
    if (NUMBER.test(next) && next !== value.text) onEdit(value, next);
  };
  if (draft === null) {
    return <button type="button" className="condition-value" aria-label={`${value.text}${unit} 고치기`} onClick={() => setDraft(value.text)}>{value.text}{unit}</button>;
  }
  return (
    <span className="condition-value editing">
      <input
        ref={input} autoFocus aria-label="새 값" inputMode="decimal" value={draft} style={{ width: `${Math.max(2, draft.length) + 1}ch` }}
        onChange={(event) => setDraft(event.target.value.replace(/[^\d.]/g, ""))} onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") event.currentTarget.blur();
          if (event.key === "Escape") {
            event.stopPropagation();
            setDraft(null);
          }
          if (event.key === "ArrowUp" || event.key === "ArrowDown") {
            event.preventDefault();
            const digits = draft.split(".")[1]?.length ?? 0;
            const next = Number(draft || 0) + (event.key === "ArrowUp" ? 1 : -1) * 10 ** -digits;
            if (next >= 0) setDraft(next.toFixed(digits));
          }
        }}
      />
      {unit}
    </span>
  );
}
