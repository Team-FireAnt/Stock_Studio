import { useState } from "react";
import { StockName } from "@/components/stock";
import { classes, Empty, Loaded, NumberField } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { dayLabel, timeLabel } from "@/lib/clock";
import { number, plainPercent, won } from "@/lib/format";
import { setQueryData } from "@/lib/query";
import { showToast } from "@/lib/toast";
import type { Constitution, Limits } from "@/lib/types";
import { KEYS } from "@/lib/user-socket";
import { useConstitution } from "@/stock/orders";
import { changesOf, limitText, RULES, wantedLimits, type LimitKey, type LimitRule } from "./limits";

/** 스스로 정하는 한도(FE-MY-03). */
export function ConstitutionTab() {
  const constitution = useConstitution();
  return (
    <>
      <Loaded query={constitution} rows={6}>{(data) => <LimitsCard data={data} />}</Loaded>
      <div className="my-columns even">
        <section className="card card-pad about-limits">
          <h2>한도를 바꾸면</h2>
          <dl>
            <dt>더 엄격하게 바꿀 때</dt><dd>저장하면 바로 적용돼요.</dd>
            <dt>더 느슨하게 바꿀 때</dt><dd>다음 거래일부터 적용돼요. 손실을 본 날 급하게 한도를 푸는 일을 막아요.</dd>
            <dt>전략과 AI</dt><dd>이 한도를 바꿀 수 없어요. 매매 전략이 낸 주문도 직접 낸 주문과 똑같이 막아요.</dd>
            <dt>파는 주문</dt><dd>막지 않아요. 언제든 줄일 수 있어야 하니까요.</dd>
          </dl>
        </section>
        <section className="card card-pad">
          <h2>오늘 막힌 주문</h2>
          <Loaded query={constitution} rows={3}>{(data) => <BlockedList blocked={data.blocked} />}</Loaded>
        </section>
      </div>
    </>
  );
}

function LimitsCard({ data }: { data: Constitution }) {
  const [edits, setEdits] = useState<Partial<Limits>>({});
  const [busy, setBusy] = useState(false);
  const draft: Limits = { ...wantedLimits(data), ...edits };
  const changes = changesOf(data, draft);
  const save = async () => {
    setBusy(true);
    try {
      const saved = await api.put<Constitution>(KEYS.constitution, { limits: Object.fromEntries(changes.map(({ key, to }) => [key, to])) });
      setQueryData<Constitution>(KEYS.constitution, saved);
      setEdits({});
      const later = changes.some((change) => change.when === "later");
      const now = changes.some((change) => change.when === "now");
      const from = saved.pending ? dayLabel(saved.pending.from) : "다음 거래일";
      showToast(later ? `${now ? "엄격해진 한도는 바로, 느슨해진 한도는 " : ""}${from}부터 적용해요.` : "한도를 바로 적용했어요.", "good");
    } catch (error) {
      showToast(reasonOf(error), "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card card-pad">
      <div className="card-head"><h2>내가 정한 한도</h2><span className="muted small-text">엄격하게 바꾸면 바로, 느슨하게 바꾸면 다음 거래일부터</span></div>
      <form onSubmit={(event) => { event.preventDefault(); if (changes.length) void save(); }}>
        <ul className="limit-list">
          {RULES.map((rule) => <LimitRow key={rule.key} rule={rule} data={data} value={draft[rule.key]} when={changes.find((change) => change.key === rule.key)?.when ?? null} onChange={(value) => setEdits((now) => ({ ...now, [rule.key]: value }))} />)}
        </ul>
        <div className="form-foot">
          <span className="muted small-text grow">비워 두면 그 한도는 두지 않아요. 한도는 한 벌이고 지금 연결된 계좌에 적용해요.</span>
          {changes.length > 0 && <button type="button" className="button" onClick={() => setEdits({})}>되돌리기</button>}
          <button type="submit" className="button primary" disabled={busy || changes.length === 0}>저장</button>
        </div>
      </form>
    </section>
  );
}

function LimitRow({ rule, data, value, when, onChange }: { rule: LimitRule; data: Constitution; value: number | null; when: "now" | "later" | null; onChange: (value: number | null) => void }) {
  const { key, label, about, unit, min, max, digits = 0, step } = rule;
  const now = data.limits[key];
  const waiting = data.pending && key in data.pending.limits ? data.pending.limits[key] ?? null : undefined;
  return (
    <li>
      <div><strong>{label}</strong><p className="muted">{about}</p></div>
      <div>
        <NumberField label={`${label} 한도`} value={value} unit={unit} min={min} max={max} digits={digits} placeholder="한도 없음" step={(current, direction) => Math.max(min, (current ?? 0) + direction * step)} onChange={onChange} />
        <p className={classes("limit-when", when)}>
          {when === "now" ? "저장하면 바로 적용돼요." : when === "later" ? `저장하면 다음 거래일부터예요. 그때까지는 ${limitText(key, now)}`
            : waiting !== undefined ? `${dayLabel(data.pending!.from)}부터예요. 그때까지는 ${limitText(key, now)}` : ""}
        </p>
      </div>
      <div className="limit-used">{(key === "daily_buy" || key === "daily_loss") && <Used rule={key} used={data.used[key]} limit={now} />}</div>
    </li>
  );
}

function Used({ rule, used, limit }: { rule: LimitKey; used: number; limit: number | null }) {
  const share = limit ? Math.min(1, used / limit) : 0;
  return (
    <>
      <span><span className="muted">{rule === "daily_buy" ? "오늘 산 금액" : "오늘 손실"}</span> <b>{won(used)}</b>{limit !== null && <span className="muted"> {plainPercent(share * 100, 0)}</span>}</span>
      {limit !== null && <span className={classes("progress", share >= 1 && "full")}><span style={{ width: `${share * 100}%` }} /></span>}
    </>
  );
}

function BlockedList({ blocked }: { blocked: Constitution["blocked"] }) {
  if (blocked.length === 0) return <Empty title="오늘 막힌 주문이 없어요">한도를 넘는 주문이 들어오면 까닭과 함께 여기에 적어요.</Empty>;
  return (
    <ul className="blocked-list">
      {blocked.map((item, index) => (
        <li key={index}>
          <StockName code={item.code} name={item.name} size={30} />
          <div className="grow"><p>{number(item.shares)}주{item.price !== null && `, ${won(item.price)}`} <span className="muted">{item.source === "strategy" ? "매매 전략" : "직접"}</span></p><p className="soft">{item.message}</p></div>
          <time className="muted">{timeLabel(item.t, true)}</time>
        </li>
      ))}
    </ul>
  );
}
