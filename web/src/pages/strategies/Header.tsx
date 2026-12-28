import type { ReactNode } from 'react';
import { NavLink } from 'react-router';
import type { Strategy } from '../../api/types';
import { StrategyLamp } from '../../parts/StrategyLamp';
import { nameIn } from '../../state/names';
import { useStore } from '../../state/store';
import { livePath } from '../../state/switching';
import { useTitle } from '../../state/title';
import { Button, cx, Icon, IconButton } from '../../ui';
import type { StrategyFile } from './file';
import styles from './Header.module.css';
import { setLayout, useLayout } from './layout';

/** 지금 화면에 보이는 코드의 이름. 아직 저장하지 않은 이름도 바로 보인다 */
export const nameOf = (file: StrategyFile, row: Strategy | undefined) => nameIn(file.source) ?? row?.name ?? '전략';

export interface HeaderProps {
  file: StrategyFile;
  row: Strategy | undefined;
  /** 실행 상황을 보는지. 아니면 만들기다 */
  live: boolean;
  onRename: () => void;
  /** 목록을 여는 버튼. 화면의 너비에 따라 다르다 */
  list: ReactNode;
  /** 칸을 켜고 끄는 버튼을 둘지. 좁은 화면에서는 탭이 대신한다 */
  areas: boolean;
}

/** 열어 둔 전략의 이름과 등, 두 화면(만들기, 실행 상황), 저장 상태 */
export function Header({ file, row, live, onRename, list, areas }: HeaderProps) {
  const { past, future } = useStore(file.state);
  const charts = useLayout('charts');
  const chat = useLayout('chat');
  const name = nameOf(file, row);
  useTitle(live ? `${name} 실행 상황` : name);
  return (
    <header className={styles.header}>
      {list}
      <h2 className={cx(styles.name, 'ellipsis')}>{name}</h2>
      <IconButton icon="pencil" size="s" label="이름 바꾸기" disabled={!row} onClick={onRename} />
      {row && <StrategyLamp row={row} className={styles.lamp} />}
      <nav aria-label={name} className={styles.views}>
        <NavLink to={`/strategies/${file.id}`} end>만들기</NavLink>
        <NavLink to={livePath(file.id)}>실행 상황</NavLink>
      </nav>
      {!live && (
        <div className={styles.end}>
          <Saved file={file} />
          <IconButton icon="undo" size="s" label="되돌리기" blocked={!past.length} onClick={file.undo} />
          <IconButton icon="redo" size="s" label="다시 하기" blocked={!future.length} onClick={file.redo} />
          {areas && (
            <>
              <i className={styles.line} />
              <IconButton
                icon="candle" size="s" label={charts ? '차트 접기' : '차트 펴기'} pressed={charts}
                onClick={() => setLayout({ charts: !charts })}
              />
              <IconButton
                icon="chat" size="s" label={chat ? 'AI 대화 접기' : 'AI 대화 펴기'} pressed={chat}
                onClick={() => setLayout({ chat: !chat })}
              />
            </>
          )}
        </div>
      )}
    </header>
  );
}

/** 저장 상태. 저장하지 못했으면 바로 아래의 띠가 까닭과 할 일을 알린다 */
function Saved({ file }: { file: StrategyFile }) {
  const { now, saved, saving, error, theirs } = useStore(file.state);
  const bad = theirs !== null || error !== null;
  const said = theirs !== null ? '저장을 멈췄어요' : error ? '저장하지 못했어요' : saving ? '저장 중' : now !== saved ? '고치는 중' : '저장했어요';
  return (
    <span role="status" className={cx(styles.saved, bad && styles.bad)}>
      {bad ? <Icon name="warning" size={16} /> : said === '저장했어요' && <Icon name="check" size={16} />}
      {said}
    </span>
  );
}

export interface TroubleProps {
  file: StrategyFile;
  /** 지금 화면의 코드로 새 전략을 만든다 */
  onKeepAsNew: () => void;
}
/** 저장하지 못했거나, 다른 곳에서 같은 전략을 고쳤을 때 */
export function Trouble({ file, onKeepAsNew }: TroubleProps) {
  const { error, theirs } = useStore(file.state);
  if (theirs !== null)
    return (
      <div role="alert" className={styles.trouble}>
        <Icon name="warning" size={18} />
        <p>
          <b>다른 탭이나 기기에서 이 전략을 고쳤어요.</b> 어느 코드를 남길지 골라 주세요.
        </p>
        <Button size="s" onClick={() => void file.keepMine()}>이 화면의 코드로 저장</Button>
        <Button size="s" onClick={() => file.takeTheirs()}>다른 곳의 코드 열기</Button>
        <Button size="s" onClick={onKeepAsNew}>둘 다 남기기</Button>
      </div>
    );
  if (!error) return null;
  const gone = error.status === 404;
  return (
    <div role="alert" className={styles.trouble}>
      <Icon name="warning" size={18} />
      <p>
        <b>{gone ? '다른 곳에서 지운 전략이에요.' : error.message}</b> 고친 내용은 이 브라우저에 남아 있어요.
      </p>
      {gone ? (
        <Button size="s" onClick={onKeepAsNew}>새 전략으로 저장</Button>
      ) : (
        <Button size="s" icon="refresh" onClick={() => void file.save()}>다시 시도</Button>
      )}
    </div>
  );
}
