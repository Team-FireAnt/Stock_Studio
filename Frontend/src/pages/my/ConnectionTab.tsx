import { useState } from "react";
import { Link } from "@/components/link";
import { classes, confirmAction, Dialog, Loaded } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { momentLabel } from "@/lib/clock";
import { invalidate, setQueryData } from "@/lib/query";
import { showToast } from "@/lib/toast";
import type { Connection } from "@/lib/types";
import { KEYS } from "@/lib/user-socket";
import { afterOrder, useConstitution } from "@/stock/orders";
import { brokerName, useConnection } from "@/strategy/account";
import { useLive } from "@/strategy/live";
import { limitText, RULES } from "./limits";

type Broker = Connection["brokers"][number];

/** 증권사 계좌의 연결과 끊기(FE-ACCT-02, 03, 05). 키는 서버로만 보내고 화면에 다시 보여 주지 않는다. 연결하거나 끊은 것은 서버가 알림으로 알린다. */
export function ConnectionTab() {
  const connection = useConnection();
  return <Loaded query={connection} rows={5}>{(data) => (data.kind === "real" ? <Connected connection={data} /> : <Choose connection={data} />)}</Loaded>;
}

function settle(connection: Connection): void {
  setQueryData<Connection>(KEYS.connection, connection);
  invalidate((key) => key === KEYS.live || key === KEYS.connection);
  afterOrder();
}

function Connected({ connection }: { connection: Connection }) {
  const [busy, setBusy] = useState(false);
  const name = brokerName(connection);
  const disconnect = async () => {
    const yes = await confirmAction({
      title: `${name} 계좌를 끊을까요?`, yes: "끊기", danger: true,
      body: "넣었던 키를 서버에서 지우고 모의 계좌로 돌아가요. 기다리는 주문은 취소되고, 켜 둔 매매 전략의 주문도 이제 모의 계좌로 나가요. 증권사 계좌의 주식은 그대로 있어요.",
    });
    if (!yes) return;
    setBusy(true);
    try {
      settle(await api.delete<Connection>(KEYS.connection));
    } catch (error) {
      showToast(reasonOf(error), "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card card-pad connection-card">
      <h2><span className="lamp on" /> {name} 계좌가 연결돼 있어요</h2>
      <p className="soft">{connection.connected_t && `${momentLabel(connection.connected_t)}에 연결했어요. `}직접 내는 주문과 켜 둔 매매 전략의 주문이 모두 이 계좌로 나가요.</p>
      <button type="button" className="button danger" disabled={busy} onClick={() => void disconnect()}>연결 끊기</button>
    </section>
  );
}

function Choose({ connection }: { connection: Connection }) {
  const [picked, setPicked] = useState<string | null>(null);
  const broker = connection.brokers.find((item) => item.id === picked) ?? null;
  return (
    <>
      <section className="card card-pad connection-card">
        <h2>지금은 모의 계좌예요</h2>
        <p className="soft">가짜 돈으로 사고팔아요. 실제 주문은 나가지 않아요. 증권사 계좌를 연결하면 그때부터 주문이 실제로 나가요.</p>
      </section>
      <section className="card card-pad connection-card">
        <h2>증권사 계좌 연결</h2>
        <div className="broker-list" role="radiogroup" aria-label="증권사">
          {connection.brokers.map((item) => (
            <button key={item.id} type="button" role="radio" aria-checked={item.id === picked} onClick={() => setPicked(item.id)}>
              <strong>{item.name}</strong>{item.available === false && <small className="muted">준비 중</small>}
            </button>
          ))}
        </div>
        {broker && <BrokerForm key={broker.id} broker={broker} />}
      </section>
    </>
  );
}

function BrokerForm({ broker }: { broker: Broker }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const filled = broker.fields.every((field) => values[field.key]?.trim());
  const closed = broker.available === false;
  const connect = async () => {
    setBusy(true);
    setProblem(null);
    try {
      settle(await api.post<Connection>(KEYS.connection, { broker: broker.id, values, confirmed: true }));
    } catch (error) {
      setProblem(reasonOf(error));
    } finally {
      setValues({}); // 되든 안 되든 넣은 키를 화면에 남기지 않는다(FE-ACCT-03)
      setAsking(false);
      setBusy(false);
    }
  };
  return (
    <form className="broker-form" autoComplete="off" onSubmit={(event) => { event.preventDefault(); if (filled && !closed) setAsking(true); }}>
      {broker.note && <p className="notice">{broker.note}</p>}
      {broker.fields.map((field) => (
        <label key={field.key} className="field">
          <span className="label">{field.label}</span>
          <input className="input" type={field.secret ? "password" : "text"} name={`broker-${field.key}`} autoComplete="off" spellCheck={false} disabled={closed || busy} value={values[field.key] ?? ""} onChange={(event) => setValues((now) => ({ ...now, [field.key]: event.target.value }))} />
        </label>
      ))}
      {problem && <p className="notice bad" role="alert">{problem}</p>}
      <p className="muted small-text">키는 서버로만 보내고 브라우저에 저장하지 않아요. 넣은 뒤에는 다시 보여 주지 않아요.</p>
      <button type="submit" className="button primary" disabled={!filled || closed || busy}>{busy ? "연결하는 중" : "연결하기"}</button>
      {asking && <ConfirmReal broker={broker} busy={busy} onClose={() => setAsking(false)} onYes={() => void connect()} />}
    </form>
  );
}

/** 실제 계좌를 연결할 때 한 번 받는 확인(FE-ACCT-05). 주문마다 받지 않는다. */
function ConfirmReal({ broker, busy, onClose, onYes }: { broker: Broker; busy: boolean; onClose: () => void; onYes: () => void }) {
  const { on } = useLive();
  const { data } = useConstitution();
  const unlimited = data && RULES.every((rule) => data.limits[rule.key] === null);
  return (
    <Dialog
      title="실제 계좌를 연결할까요?" width={480} onClose={onClose}
      foot={<><button type="button" className="button" onClick={onClose}>닫기</button><button type="button" className="button danger" disabled={busy} onClick={onYes}>확인하고 연결하기</button></>}
    >
      <div className="confirm-real">
        <p>연결하면 그때부터 <b>실제 돈으로 {broker.name}에 주문이 나가요.</b> 주문마다 다시 묻지 않아요.</p>
        {broker.note && <p className="notice">{broker.note}</p>}
        {on && <p className="notice warn"><span>매매 전략 <b>{on.name}</b>이 켜져 있어요. 연결하면 이 전략의 주문도 실제로 나가요.</span></p>}
        <div>
          <h3>지금의 거래 헌법</h3>
          {data && <dl className="kv">{RULES.map((rule) => [<dt key={rule.key}>{rule.label}</dt>, <dd key={`${rule.key}-v`} className={classes(data.limits[rule.key] === null && "muted")}>{limitText(rule.key, data.limits[rule.key])}</dd>])}</dl>}
          {unlimited && <p className="muted small-text">정해 둔 한도가 없어요. <Link className="link" to="/my/constitution">거래 헌법</Link>에서 먼저 정할 수 있어요.</p>}
        </div>
      </div>
    </Dialog>
  );
}
