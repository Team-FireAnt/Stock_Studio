import type { ReactNode } from 'react';
import { ButtonLink, Empty, ErrorBox, Panel } from '../../ui';
import { ScreenBones } from './Screen';
import type { RunState } from './runFeed';
import { useRun } from './useRun';
import type { RunView } from './merge';

/** 읽은 실행. error 는 마지막으로 다시 읽지 못한 까닭이고, 그동안 화면은 멈춰 있다 */
export interface Loaded extends Pick<RunState, 'error'> {
  view: RunView;
  /** 전부 다시 읽는다 */
  reload: () => void;
}

export interface RunGateProps {
  id: number;
  /** 없는 실행일 때 갈 곳 */
  back: { to: string; label: string };
  children: (loaded: Loaded) => ReactNode;
}

/** 실행 하나를 실시간으로 읽어서 준다. 읽는 동안과 읽지 못했을 때는 여기서 그린다 */
export function RunGate({ id, back, children }: RunGateProps) {
  const { view, error, reload } = useRun(id);
  if (view) return children({ view, error, reload });
  if (!error) return <ScreenBones />;
  const wrongAddress = error.status >= 400 && error.status < 500; // 없는 번호이거나 번호가 아니다. 다시 읽어도 같은 답이 온다
  return (
    <Panel>
      {wrongAddress ? (
        <Empty
          title="없는 실행이에요" text="주소를 다시 확인해 주세요."
          action={<ButtonLink to={back.to}>{back.label}</ButtonLink>}
        />
      ) : (
        <ErrorBox error={error} onRetry={reload} />
      )}
    </Panel>
  );
}
