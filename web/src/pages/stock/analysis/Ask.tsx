import { useLayoutEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import type { AskReply } from '../../../api/types';
import { useDayName } from '../../../state/day';
import { useHas, useStatus, useUnopened } from '../../../state/status';
import { useStore } from '../../../state/store';
import { Button, cx, Icon, IconButton, Panel } from '../../../ui';
import { canOpen } from '../news';
import { ask, clearTalk, isWaiting, talkOf, type Turn } from './asked';
import styles from './Ask.module.css';
import { josa } from './words';

const BY: Record<AskReply['provider'], string> = {
  claude: 'Claude가 저장된 사실로 쓴 답이에요', rules: '정해 둔 규칙으로 저장된 사실을 찾은 답이에요',
};

export interface AskProps {
  symbol: string;
  name: string;
  /** 지금 고른 다른 종목. 이 종목과의 관계를 물어볼 수 있게 한다 */
  other: string | undefined;
}

/** 이 종목에 대해 묻고 답을 받는다. 저장된 사실만 답하고, 예측이나 추천은 하지 않는다 */
export function Ask({ symbol, name, other }: AskProps) {
  const turns = useStore(talkOf(symbol));
  const waiting = isWaiting(turns);
  const [text, setText] = useState('');
  const log = useRef<HTMLDivElement>(null);
  const { short } = useDayName();
  const filed = useHas('filings');
  const oneDay = useStatus()?.days.length === 1;
  const unopened = useUnopened();
  const ideas = [ // 지금 읽는 시세로 답할 수 있는 것만 권한다. 하루뿐이면 지난 기록을 셀 수 없고, 정규장이 처음 열리기 전에는 그날의 기록도 없다
    `${short} 시세와 함께 있던 일을 알려 줘`,
    !unopened && (oneDay ? '고가와 저가는 언제 나왔어?' : `${name} 오를 때 같이 움직인 종목은?`),
    other && `${josa(other, '과', '와')} 어떤 관계야?`,
    filed ? '최근 공시 알려 줘' : !unopened && '언제 거래가 제일 많았어?',
  ].filter((idea) => typeof idea === 'string');

  // 마지막 물음을 맨 위로 올린다. 답이 길어도 첫 줄부터 읽게 된다
  useLayoutEffect(() => {
    const box = log.current;
    const asked = box?.querySelectorAll<HTMLElement>('[data-asked]');
    if (box && asked?.length) box.scrollTop = asked[asked.length - 1]!.offsetTop - 4;
  }, [turns]);

  function send(e: FormEvent) {
    e.preventDefault();
    const question = text.trim();
    if (!question || waiting) return;
    void ask(symbol, question);
    setText('');
  }
  return (
    <Panel
      title="물어보기" flush className={styles.panel}
      actions={
        turns.length > 0 && <IconButton icon="trash" size="s" label="대화 지우기" onClick={() => clearTalk(symbol)} />
      }
    >
      <div ref={log} role="log" aria-label="묻고 답한 내용" className={styles.log}>
        {turns.length === 0 && <p className={styles.about}>저장된 {filed ? '시세, 공시, 관계' : '시세와 관계'}에서 찾아 답해요. 예측이나 추천은 하지 않아요.</p>}
        {turns.map((turn, i) => (
          <TurnItem key={i} turn={turn} symbol={symbol} onAgain={() => void ask(symbol, turn.question)} />
        ))}
        <div className={styles.ideas}>
          {ideas.filter((q) => !turns.some((t) => t.question === q)).map((q) => (
            <button key={q} type="button" disabled={waiting} onClick={() => void ask(symbol, q)}>{q}</button>
          ))}
        </div>
      </div>
      <form className={styles.ask} onSubmit={send}>
        <input
          value={text} maxLength={500} placeholder="이 종목에 대해 물어보기" aria-label="물어볼 말" autoComplete="off"
          onChange={(e) => setText(e.target.value)}
        />
        <IconButton
          type="submit" icon="send" label="보내기" size="s" blocked={!text.trim() || waiting}
          className={cx(text.trim() && !waiting && styles.ready)}
        />
      </form>
    </Panel>
  );
}

interface TurnItemProps {
  turn: Turn;
  symbol: string;
  onAgain: () => void;
}

function TurnItem({ turn: { question, reply, error }, symbol, onAgain }: TurnItemProps) {
  return (
    <>
      <p data-asked className={styles.mine}>{question}</p>
      {error ? (
        <div role="alert" className={styles.failed}>
          <p>{error}</p>
          <Button size="s" icon="refresh" onClick={onAgain}>다시 묻기</Button>
        </div>
      ) : reply ? (
        <div className={styles.answer}>
          {reply.blocks.map((block) => (
            <section key={block.title}>
              <h3>{block.title}</h3>
              <ul>{block.lines.map((line) => <li key={line.text}><Line line={line} symbol={symbol} /></li>)}</ul>
            </section>
          ))}
          <small>{BY[reply.provider]}. {reply.note}</small>
        </div>
      ) : (
        <p role="status" className={styles.waiting}><span />저장된 사실을 찾는 중</p>
      )}
    </>
  );
}

type AnswerLine = AskReply['blocks'][number]['lines'][number];

/** 답의 한 줄. 출처가 있으면 원문으로, 다른 종목 이야기면 그 종목의 분석으로 갈 수 있다 */
const Line = ({ line: { text, link, symbol: about }, symbol }: { line: AnswerLine; symbol: string }) => (
  <>
    {text}
    {link && canOpen(link) && (
      <a href={link} target="_blank" rel="noreferrer" className={styles.go}>
        원문<Icon name="external" size={13} label="새 창에서 열기" />
      </a>
    )}
    {about && about !== symbol && (
      <Link to={`/stock/${about}/analysis`} className={styles.go}>분석 보기<Icon name="chevron-right" size={13} /></Link>
    )}
  </>
);
