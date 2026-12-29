import { useState } from 'react';
import type { Strategy } from '../../api/types';
import { useFocusMain } from '../../parts/useFocusMain';
import { isOn, live, liveOf, useLive } from '../../state/liveStrategies';
import { useTitle } from '../../state/title';
import { Button, ButtonLink, Empty, ErrorBox, Panel } from '../../ui';
import { LiveScreen } from '../runs/LiveScreen';
import { ScreenBones } from '../runs/Screen';
import styles from './Live.module.css';
import { StartForm } from './StartForm';

export interface LiveProps {
  /** 전략의 번호. 전략을 지워도 켜 둔 것은 서버에 남아 있다 */
  id: number;
  row: Strategy | undefined;
}

/**
 * 실행 상황: 이 전략을 시세 서버에 켜 둔 것(#115). 켜 둔 것이 없으면 종목과 돈을 적어 켠다.
 * 끄거나 멈춘 뒤에도 결과는 같은 종류의 전략을 새로 켤 때까지 남아 있다.
 */
export function Live({ id, row }: LiveProps) {
  const board = useLive();
  const entry = liveOf(board.entries, id);
  /** 꺼진 것의 결과를 보다가 다시 켜려고 할 때 */
  const [again, setAgain] = useState(false);
  const focusMain = useFocusMain();
  useTitle(row || !entry?.owner ? null : `${entry.owner.name} 실행 상황`); // 지운 전략은 머리에 이름이 없다

  function show() {
    setAgain(false);
    focusMain(); // 누른 버튼이 사라진다
  }

  return (
    <div className={styles.live}>
      {!board.entries ? (
        board.error ? <Panel><ErrorBox error={board.error} onRetry={live.restore} /></Panel> : <ScreenBones />
      ) : entry && (isOn(entry) || !again || !row) ? (
        <LiveScreen
          entry={entry}
          title={entry.owner && entry.owner.name !== row?.name ? <>{row && <small className={styles.then}>켤 때 이름</small>} {entry.owner.name}</> : (row?.name ?? '전략')}
          actions={!isOn(entry) && row && <Button size="s" kind="primary" onClick={() => setAgain(true)}>다시 켜기</Button>}
        />
      ) : row ? (
        <Panel>
          <StartForm row={row} entries={board.entries} onStarted={show} />
          {entry && <p className={styles.back}><Button size="s" kind="quiet" onClick={show}>지난 결과로 돌아가기</Button></p>}
        </Panel>
      ) : (
        <Panel>
          <Empty
            icon="document" title="없는 전략이에요" text="이미 지웠을 수 있어요."
            action={<ButtonLink to="/strategies">내 전략으로 가기</ButtonLink>}
          />
        </Panel>
      )}
    </div>
  );
}
