import { useState } from 'react';
import { useParams } from 'react-router';
import { useApi } from '../api/client';
import type { Backtest } from '../api/types';
import { useTitle } from '../state/title';
import { ButtonLink, ErrorBox, Page, Panel } from '../ui';
import type { Later } from './debug/Charts';
import s from './debug/Debug.module.css';
import { Debugger } from './debug/Debugger';
import { useSession } from './debug/useSession';
import { Waiting } from './debug/Waiting';

export default function Debug() {
  const { id, no } = useParams();
  const session = useSession(Number(id), Number(no));
  const backtest = useApi<Backtest>(`/backtests/${id}`).data;
  const [later, setLater] = useState<Later>('dim'); // 다른 거래로 넘어가도 고른 대로 둔다
  useTitle(session.data && `${session.data.trade.no}번 거래 ${session.data.trade.name}`);

  return (
    <Page title="전략 디버거" hideTitle fill className={s.page}>
      {session.data ? (
        <Debugger key={`${id}/${no}`} session={session.data} {...{ backtest, later }} onLater={setLater} />
      ) : session.error ? (
        <Panel>
          <ErrorBox error={session.error} onRetry={session.error.status === 404 ? undefined : session.reload} />
          <p className={s.middle}><ButtonLink to={`/backtests/${id}`} kind="quiet">백테스트 결과로 가기</ButtonLink></p>
        </Panel>
      ) : (
        <Waiting />
      )}
    </Page>
  );
}
