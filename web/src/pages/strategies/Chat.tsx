import { useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react';
import { isBlank, suggestions } from '../../editor/cards';
import { useHas, useStatus } from '../../state/status';
import { useStore } from '../../state/store';
import { Button, cx, Icon, IconButton, Menu } from '../../ui';
import styles from './Chat.module.css';
import type { StrategyFile } from './file';
import {
  apply, ask, askAgain, askLast, chatOf, clearChat, stopWaiting, useWaiting, type Answer, type Change, type Message,
} from './talk';

export interface ChatProps {
  file: StrategyFile;
  /** 차트에 띄운 종목 */
  symbol: string;
  /** 지금 코드가 검사를 통과했는지 */
  passes: boolean;
  onLine: (line: number) => void;
}

/** 답하는 쪽. AI 키가 없으면 규칙이 답한다 */
const WHO: Record<Answer['provider'], { name: string; about: string; by: string }> = {
  claude: { name: 'Claude', about: 'Claude가 답해요', by: 'Claude가 한 답이에요' },
  rules: {
    name: '규칙 변환기', about: '정해 둔 규칙으로 문장을 읽어요. 모르는 표현이 있을 수 있어요', by: '정해 둔 규칙으로 한 답이에요',
  },
};

/** 말로 전략을 만들고 고친다. 대화는 전략마다 이 브라우저에 남는다 */
export function Chat({ file, symbol, passes, onLine }: ChatProps) {
  const messages = useStore(chatOf(file.key));
  const waiting = useWaiting(file.key);
  const { now: source } = useStore(file.state);
  const ai = useStatus()?.ai;
  const hasIndex = useHas('index');
  const log = useRef<HTMLDivElement>(null);
  const send = (text: string) => void ask(file, text, symbol);
  const last = messages.at(-1);
  const unanswered = last?.role === 'user' && !waiting;

  // 마지막에 한 말을 맨 위로 올린다. 답이 길어도 첫 줄부터 읽게 된다
  useLayoutEffect(() => {
    const box = log.current;
    const mine = box?.querySelectorAll<HTMLElement>('[data-mine]');
    if (box && mine?.length) box.scrollTop = mine[mine.length - 1]!.offsetTop - 4;
  }, [messages, waiting]);

  return (
    <div className={styles.chat}>
      <header className={styles.head}>
        <h2>AI 대화</h2>
        {ai && (
          <span className={styles.who} data-tip={WHO[ai].about}>{WHO[ai].name}</span>
        )}
        {messages.length > 0 && (
          <Menu
            label="대화 메뉴" align="end"
            trigger={(p) => <IconButton {...p} icon="more" size="s" label="대화 더 보기" className={styles.more} />}
            items={[
              { label: '대화 지우기', icon: 'trash', hint: '코드는 그대로예요', danger: true, onSelect: () => clearChat(file.key) },
            ]}
          />
        )}
      </header>
      <div ref={log} role="log" aria-label="대화 내용" className={styles.log}>
        {messages.length === 0 && !waiting && (
          <div className={styles.first}>
            <p>{isBlank(source) ? '무엇을 보고 언제 사고팔지' : '바꾸고 싶은 것을'} 말해 주세요. 코드로 옮겨 드려요.</p>
            {suggestions(source, hasIndex).map((text) => (
              <button key={text} type="button" className={styles.idea} onClick={() => send(text)}>{text}</button>
            ))}
          </div>
        )}
        {messages.map((m, i) => (
          <Turn
            key={i} message={m} last={i === messages.length - 1}
            {...{ ai, file, source, passes, waiting, send, onLine }}
          />
        ))}
        {waiting && (
          <div role="status" className={styles.waiting}>
            <span />
            답을 기다리는 중
          </div>
        )}
        {unanswered && (
          <div role="alert" className={styles.failed}>
            <p>{last.failed === null ? '답을 기다리지 않고 멈췄어요.' : <b>{last.failed ?? '답을 받지 못했어요.'}</b>}</p>
            <Button size="s" icon="refresh" onClick={() => askLast(file, symbol)}>다시 보내기</Button>
          </div>
        )}
      </div>
      <Ask first={isBlank(source) && !last} waiting={waiting} onSend={send} onStop={() => stopWaiting(file.key)} />
    </div>
  );
}

interface TurnProps extends Pick<ChatProps, 'file' | 'passes' | 'onLine'> {
  message: Message;
  /** 지금 답하는 쪽 */
  ai: Answer['provider'] | undefined;
  last: boolean;
  source: string;
  waiting: boolean;
  send: (text: string) => void;
}
function Turn({ message, ai, last, file, source, passes, waiting, send, onLine }: TurnProps) {
  if (message.role === 'user') return <p data-mine className={styles.mine}>{message.text}</p>;
  const { text, change, unsupported, questions, provider } = message;
  // 답의 코드가 지금 들어 있지 않거나, 손절이 빠졌던 초안을 다른 곳에서 고쳤으면 이 답의 물음은 지났다
  const past = change !== null && (source === change.before || (change.draft && passes));
  return (
    <div className={styles.answer}>
      <p className={styles.text}>{text}</p>
      {ai && provider !== ai && <small className={styles.by}>{WHO[provider].by}</small>}
      {change && (
        <ChangeBox
          {...{ change, file, source, onLine }} answer={message}
          onFix={last && !waiting ? () => send(askAgain(change)) : undefined}
        />
      )}
      {unsupported.length > 0 && (
        <div className={styles.unsupported}>
          <h3>코드에 넣지 않은 말</h3>
          <ul>{unsupported.map((u) => <li key={u}>{u}</li>)}</ul>
        </div>
      )}
      {last && !past && questions.map((q) => (
        <fieldset key={q.id} className={styles.question} disabled={waiting}>
          <legend>{q.text}</legend>
          {q.options.map((o) => <Button key={o.label} size="s" onClick={() => send(o.message)}>{o.label}</Button>)}
        </fieldset>
      ))}
    </div>
  );
}

/** 이보다 많이 바뀌면 접어 둔다 */
const FEW = 4;

interface ChangeBoxProps extends Pick<ChatProps, 'file' | 'onLine'> {
  change: Change;
  answer: Answer;
  source: string;
  /** 오류를 고쳐 달라고 다시 부탁하기 */
  onFix?: () => void;
}
/** 답으로 바뀐 코드. 넣지 않았으면 그 까닭과 할 일 */
function ChangeBox({ change, answer, file, source, onLine, onFix }: ChangeBoxProps) {
  const { before, after, lines, state, errors } = change;
  const [all, setAll] = useState(false);
  const code = after.split('\n');
  const shown = all ? lines : lines.slice(0, FEW);
  /** 지금 코드가 이 답의 코드 그대로인지. 그래야 줄 번호가 맞는다 */
  const same = source === after;

  if (state === 'broken')
    return (
      <div className={styles.change}>
        <h3 className={styles.bad}><Icon name="warning" size={16} /> 오류가 있어서 넣지 않았어요</h3>
        <ul className={styles.errors}>
          {errors.map((e, i) => <li key={i}><b>{e.line}행</b> {e.message}</li>)}
        </ul>
        <details>
          <summary>받은 코드 보기 <Icon name="chevron-down" size={16} /></summary>
          <pre tabIndex={0}>{after}</pre>
        </details>
        {onFix && <Button size="s" onClick={onFix}>고쳐 달라고 하기</Button>}
      </div>
    );
  if (state === 'late')
    return (
      <div className={styles.change}>
        <h3>답을 기다리는 동안 코드가 바뀌어서 넣지 않았어요</h3>
        <Button size="s" onClick={() => apply(file, answer)}>이 답의 코드로 바꾸기</Button>
      </div>
    );
  return (
    <div className={styles.change}>
      <h3>이렇게 바꿨어요</h3>
      {lines.length === 0 ? <p>줄을 지우기만 했어요.</p> : (
        <ul className={styles.lines}>
          {shown.map((n) => (
            <li key={n}>
              <button type="button" disabled={!same} onClick={() => onLine(n)}>
                <span>{n}</span>
                <code>{code[n - 1]?.trim() || '빈 줄'}</code>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className={styles.buttons}>
        {lines.length > FEW && (
          <Button size="s" kind="quiet" onClick={() => setAll(!all)}>
            {all ? '접기' : `${lines.length - FEW}줄 더 보기`}
          </Button>
        )}
        {source === before ? (
          <Button size="s" icon="redo" onClick={() => file.edit(after)}>다시 넣기</Button>
        ) : (
          <Button size="s" icon="undo" onClick={() => file.edit(before)}>{same ? '되돌리기' : '이 답 전의 코드로'}</Button>
        )}
      </div>
    </div>
  );
}

interface AskProps {
  /** 아직 아무것도 없는 전략이면 바로 적을 수 있게 한다 */
  first: boolean;
  waiting: boolean;
  onSend: (text: string) => void;
  onStop: () => void;
}
function Ask({ first, waiting, onSend, onStop }: AskProps) {
  const [text, setText] = useState('');
  const ready = text.trim() !== '' && !waiting;
  function send() {
    if (!ready) return;
    onSend(text.trim());
    setText('');
  }
  function key(e: KeyboardEvent) {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return; // 한글을 조합하는 중의 Enter 는 글자를 마칠 뿐이다
    e.preventDefault();
    send();
  }
  return (
    <div className={styles.ask}>
      <textarea
        autoFocus={first} rows={2} value={text} maxLength={2000} placeholder="말로 부탁하기" aria-label="AI에게 부탁할 말"
        onChange={(e) => setText(e.target.value)} onKeyDown={key}
      />
      {waiting ? (
        <IconButton icon="stop" label="그만 기다리기" onClick={onStop} />
      ) : (
        <IconButton icon="send" label="보내기" blocked={!ready} className={cx(ready && styles.ready)} onClick={send} />
      )}
    </div>
  );
}
