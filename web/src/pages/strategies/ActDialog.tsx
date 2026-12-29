import { useEffect, useState, type SyntheticEvent } from 'react';
import { api } from '../../api/client';
import { compileSource } from '../../api/compile';
import type { GalleryItem, Strategy } from '../../api/types';
import { NAME_MAX } from '../../state/names';
import { isOn, live, liveOf } from '../../state/liveStrategies';
import { useStore } from '../../state/store';
import { toast } from '../../state/toast';
import { Button, Dialog, Empty, ErrorBox, Field, Icon, Skeleton, TextField } from '../../ui';
import styles from './ActDialog.module.css';
import { LiveLamp } from './LiveLamp';
import { openedFile, remove, rename } from './strategies';
import { useAction } from './useAction';
import { useChartSymbol } from './useStocks';
import { writtenIn } from './written';

/** 전략 하나에 하는 일 가운데 먼저 묻거나 적어야 하는 것 */
export interface Act {
  kind: 'rename' | 'share' | 'remove';
  row: Strategy;
}
interface BodyProps {
  row: Strategy;
  onClose: () => void;
}

const TITLE = { rename: '이름 바꾸기', share: '차트 공유하기', remove: '전략 지우기' } as const;
const BODY = { rename: Rename, share: Share, remove: Remove } as const;

export interface ActDialogProps {
  /** 없으면 닫혀 있다 */
  act: Act | null;
  onClose: () => void;
  onRemoved: (id: number) => void;
}
export function ActDialog({ act, onClose, onRemoved }: ActDialogProps) {
  const Body = act && BODY[act.kind];
  const size = act?.kind === 'share' ? 'm' : 's';
  return (
    <Dialog open={act !== null} onClose={onClose} title={act ? TITLE[act.kind] : ''} size={size}>
      {act && Body && <Body row={act.row} onClose={onClose} onRemoved={onRemoved} />}
    </Dialog>
  );
}

const Problem = ({ text }: { text: string }) => (
  <p role="alert" className={styles.problem}>
    <Icon name="warning" size={18} />
    {text}
  </p>
);

function Rename({ row, onClose }: BodyProps) {
  const [name, setName] = useState(row.name);
  const { busy, error, run } = useAction();
  const next = name.trim();
  async function submit(e: SyntheticEvent) {
    e.preventDefault();
    if (!next) return;
    if (next === row.name || (await run(() => rename(row, next)))) onClose();
  }
  return (
    <form className={styles.form} onSubmit={submit}>
      <TextField
        label="전략 이름" value={name} onChange={setName} maxLength={NAME_MAX} error={next ? error : '이름을 적어 주세요.'}
        hint="코드 첫 줄의 이름도 함께 바뀌어요." onFocus={(e) => e.currentTarget.select()}
      />
      <div className={styles.actions}>
        <Button onClick={onClose}>취소</Button>
        <Button type="submit" kind="primary" busy={busy} disabled={!next}>바꾸기</Button>
      </div>
    </form>
  );
}

function Remove({ row, onClose, onRemoved }: BodyProps & { onRemoved: (id: number) => void }) {
  const { busy, error, run } = useAction();
  const on = isOn(liveOf(useStore(live.board).entries, row.id));
  const [wasOn] = useState(on); // 끈 뒤에도 그 줄을 남겨 두어, 누른 등에서 초점이 사라지지 않는다
  async function go() {
    if (!(await run(() => remove(row)))) return;
    toast(`‘${row.name}’ 전략을 지웠어요`);
    onClose();
    onRemoved(row.id);
  }
  return (
    <div className={styles.form}>
      <p>‘{row.name}’의 코드와 AI 대화가 사라지고, 되살릴 수 없어요.</p>
      {(on || wasOn) && (
        <p className={styles.on}>
          {on ? '켜 둔 전략은 지울 수 없어요. 먼저 꺼 주세요.' : '전략이 꺼졌어요. 이제 지울 수 있어요.'}
          <LiveLamp row={row} />
        </p>
      )}
      {error && <Problem text={error} />}
      <div className={styles.actions}>
        <Button onClick={onClose}>취소</Button>
        <Button kind="danger" busy={busy} disabled={on} onClick={go}>지우기</Button>
      </div>
    </div>
  );
}

interface ShareForm {
  source: string;
  removed: string[];
  /** 공유할 수 없는 까닭. 제목과 설명을 다 적은 뒤에야 알게 하지 않는다 */
  why: string | null;
}

function Share({ row, onClose }: BodyProps) {
  const [source] = useState(() => openedFile(row.id)?.source ?? row.source);
  const [symbol] = useChartSymbol();
  const [typed, setTyped] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [form, setForm] = useState<ShareForm | null>(null);
  const load = useAction();
  const send = useAction();
  const read = () =>
    load.run(async () => {
      const left = await api.post<Omit<ShareForm, 'why'>>('/alchemy/share-form', { source });
      const { ok } = await compileSource(left.source, symbol);
      const draws = /\b(?:plot|marker|hline)\s*\(/.test(left.source);
      const why = !ok ? '코드의 오류를 먼저 고쳐 주세요.' : draws ? null : '차트에 선이나 구간을 그리는 코드가 없어요.';
      setForm({ ...left, why });
    });
  useEffect(() => void read(), []);

  if (load.error) return <ErrorBox error={load.error} onRetry={read} />;
  if (!form) return <Skeleton height={260} />;
  if (form.why) return <Empty title="아직 공유할 수 없어요" text={form.why} action={<Button onClick={onClose}>닫기</Button>} />;
  // 매매 전략의 이름은 "하이닉스가 3% 오르면 사기"처럼 규칙을 말하는 일이 많아서 미리 채우지 않는다
  const title = typed ?? (form.removed.length ? '' : row.name);
  const { texts, names } = writtenIn(form.source);
  async function submit(e: SyntheticEvent) {
    e.preventDefault();
    const item = { title: title.trim(), description: text.trim(), source };
    if (!(await send.run(() => api.post<GalleryItem>('/gallery', item)))) return;
    toast({ level: 'good', text: '차트 코드를 공유했어요' });
    onClose();
  }
  return (
    <form className={styles.form} onSubmit={submit}>
      <TextField
        label="제목" value={title} onChange={setTyped} maxLength={60} placeholder="예: 두 종목 함께 보기"
        error={typed !== null && !title.trim() ? '제목을 적어 주세요.' : null}
      />
      <Field label="설명">
        {(c) => (
          <textarea
            {...c} rows={3} maxLength={500} value={text} placeholder="무엇을 보는 차트인지 적어 주세요."
            onChange={(e) => setText(e.target.value)}
          />
        )}
      </Field>
      <section className={styles.removed}>
        <h3>{form.removed.length ? `매매와 관련된 문장 ${form.removed.length}개는 빼고 올려요` : '뺄 문장이 없어요. 코드를 그대로 올려요'}</h3>
        <ul>
          {form.removed.map((rule, i) => (
            <li key={i}>
              <Icon name="minus" size={16} />
              {rule}
            </li>
          ))}
        </ul>
        {form.removed.length > 0 && <p>코드에 적힌 전략 이름은 제목으로 바뀌어요.</p>}
        {texts.length + names.length > 0 && (
          <>
            <h3>제목과 설명, 아래 글은 그대로 보여요</h3>
            <p>매매 규칙이 적혀 있지 않은지 확인해 주세요.</p>
            <ul className={styles.texts}>
              {texts.map((t) => <li key={t}>{t}</li>)}
            </ul>
            {names.length > 0 && <p>코드 속 이름: {names.join(', ')}</p>}
          </>
        )}
        <details>
          <summary>
            올라가는 코드 보기
            <Icon name="chevron-down" size={16} />
          </summary>
          <pre tabIndex={0} role="region" aria-label="올라가는 코드">{form.source}</pre>
        </details>
      </section>
      {send.error && <Problem text={send.error} />}
      <div className={styles.actions}>
        <Button onClick={onClose}>취소</Button>
        <Button type="submit" kind="primary" busy={send.busy} disabled={!title.trim()}>공유하기</Button>
      </div>
    </form>
  );
}
