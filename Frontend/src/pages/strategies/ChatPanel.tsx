import { useEffect, useRef, useState } from "react";
import { DiffView } from "@/alchemy/DiffView";
import { Icon } from "@/components/Icon";
import { InfoTip } from "@/components/ui";
import { AI_WAIT, api, reasonOf } from "@/lib/api";
import { createSavedStore, useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import { checkSource } from "@/vm/client";

// 말로 전략을 만든다(FE-STRAT-12). 받은 코드는 검사를 통과한 것만 넣는다.

export const CHAT_LIMIT = 2000;
const KEEP = 80; // 브라우저에 남기는 말의 수(명세 9장)
const SEND = 12; // 서버에 함께 보내는 앞의 말의 수

interface Message {
  role: "user" | "assistant";
  text: string;
  /** 이 말로 바뀐 코드. */
  before?: string;
  after?: string;
  problem?: string;
}
interface ChatAnswer { reply: string; source: string | null; mode: "ai" | "rules" }

const chatMode = createSavedStore<ChatAnswer["mode"] | null>("chat:mode", null);

const SUGGESTIONS = {
  chart: ["거래량이 평소의 3배를 넘은 구간을 노란색으로 칠해 줘", "20봉 최고가를 넘으면 알려 줘", "20봉 최저가를 깨면 차트에 표시해 줘"],
  trade: ["1.5% 떨어지면 팔아 줘", "3% 오르면 팔아 줘", "20봉 최고가를 넘으면 10주 사 줘"],
};

export function useChat(id: number) {
  const [store] = useState(() => createSavedStore<Message[]>(`chat:${id}`, []));
  const messages = useStore(store);
  return { messages, add: (message: Message) => store.set((now) => [...now, message].slice(-KEEP)), clear: () => store.set([]) };
}

export function ChatPanel({ id, kind, code, source, onApply, onClose }: {
  id: number;
  kind: "chart" | "trade" | null;
  /** 차트에 띄운 종목. */
  code: string | null;
  source: () => string;
  onApply: (source: string) => void;
  onClose: () => void;
}) {
  const { messages, add, clear } = useChat(id);
  const mode = useStore(chatMode);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const running = useRef<AbortController | null>(null);
  const suggestions = kind ? SUGGESTIONS[kind] : [...SUGGESTIONS.trade.slice(2), ...SUGGESTIONS.chart.slice(0, 2)];

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [messages.length, busy]);
  useEffect(() => () => running.current?.abort(), []);

  const send = async (words: string) => {
    const wanted = words.trim().slice(0, CHAT_LIMIT);
    if (!wanted || busy) return;
    const before = source();
    setText("");
    setBusy(true);
    add({ role: "user", text: wanted });
    const controller = new AbortController();
    running.current = controller;
    try {
      const talk = [...messages, { role: "user" as const, text: wanted }].slice(-SEND).map((message) => ({ role: message.role, text: message.text }));
      const answer = await api.post<ChatAnswer>("/api/strategies/chat", { messages: talk, source: before, code }, controller.signal, AI_WAIT);
      chatMode.set(answer.mode);
      const next = answer.source;
      if (!next || next === before) return add({ role: "assistant", text: answer.reply });
      const check = await checkSource(next);
      if (!check.ok) return add({ role: "assistant", text: answer.reply, problem: `받은 코드에 틀린 곳이 있어서 넣지 않았어요. ${check.errors[0]?.line}번째 줄: ${check.errors[0]?.message}` });
      if (source() !== before) return add({ role: "assistant", text: answer.reply, problem: "답을 기다리는 사이에 코드를 고쳐서 넣지 않았어요. 다시 부탁해 주세요." });
      onApply(next);
      add({ role: "assistant", text: answer.reply, before, after: next });
    } catch (error) {
      if (!controller.signal.aborted) add({ role: "assistant", text: "", problem: reasonOf(error) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card chat-panel" aria-label="AI 대화">
      <header>
        <h2>AI 대화</h2>
        {mode === "rules" && <span className="muted">규칙 변환기 <InfoTip>AI가 연결되어 있지 않아서, 정해 둔 말만 알아듣고 코드로 바꿔요. 아래의 예처럼 말해 보세요.</InfoTip></span>}
        <span className="grow" />
        {messages.length > 0 && <button type="button" className="icon-button" aria-label="대화 지우기" title="대화 지우기" onClick={clear}><Icon name="trash" size={17} /></button>}
        <button type="button" className="icon-button" aria-label="대화 닫기" onClick={onClose}><Icon name="close" size={18} /></button>
      </header>
      <div ref={list} className="chat-list" aria-live="polite">
        {messages.length === 0 && (
          <div className="chat-start">
            <p className="soft">바꾸고 싶은 것을 말해 주세요. 코드로 옮겨 드려요.</p>
            {suggestions.map((suggestion) => <button key={suggestion} type="button" onClick={() => void send(suggestion)}>{suggestion}</button>)}
          </div>
        )}
        {messages.map((message, index) => <ChatMessage key={index} message={message} now={source} onApply={onApply} />)}
        {busy && <p className="chat-wait"><span className="spinner" /> 코드로 옮기는 중이에요</p>}
      </div>
      <form className="chat-input" onSubmit={(event) => { event.preventDefault(); void send(text); }}>
        <textarea
          rows={2} maxLength={CHAT_LIMIT} value={text} placeholder="말로 부탁하기" aria-label="AI에게 부탁할 말" onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            void send(text);
          }}
        />
        {text.length > CHAT_LIMIT * 0.9 && <small className="muted">{text.length.toLocaleString("ko-KR")}/{CHAT_LIMIT.toLocaleString("ko-KR")}</small>}
        <button type="submit" className="icon-button" aria-label="보내기" disabled={busy || !text.trim()}><Icon name="send" size={18} /></button>
      </form>
    </section>
  );
}

function ChatMessage({ message, now, onApply }: { message: Message; now: () => string; onApply: (source: string) => void }) {
  const [open, setOpen] = useState(false);
  const { before, after } = message;
  const changed = before !== undefined && after !== undefined;
  const revert = () => {
    if (now() === after) onApply(before!);
    else if (now() !== before) showToast("그 뒤로 고친 것이 있어요. 윗줄의 되돌리기로 한 단계씩 되돌려 주세요.", "warn");
  };
  if (message.role === "user") return <p className="chat-user">{message.text}</p>;
  return (
    <div className="chat-answer">
      {message.text && <p>{message.text}</p>}
      {message.problem && <p className="notice warn">{message.problem}</p>}
      {changed && (
        <div className="chat-change">
          <div className="row">
            <Icon name="check" size={16} />
            <span className="grow">코드를 바꿨어요</span>
            <button type="button" className="text-button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "접기" : "바뀐 줄"}</button>
            <button type="button" className="text-button" onClick={revert}>되돌리기</button>
          </div>
          {open && <DiffView before={before!} after={after!} label="바뀐 줄" />}
        </div>
      )}
    </div>
  );
}
