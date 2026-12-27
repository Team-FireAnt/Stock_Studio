import { useState } from 'react';
import { Button, type ButtonProps } from '../../ui';

export interface RunButtonProps extends Pick<ButtonProps, 'kind' | 'children'> {
  onRun: () => Promise<unknown>;
}

/** 결과 옆에서 곧바로 다시 돌리는 버튼. 서버가 받을 때까지 두 번 누르지 못한다 */
export function RunButton({ onRun, ...button }: RunButtonProps) {
  const [busy, setBusy] = useState(false);
  async function run() {
    setBusy(true);
    await onRun();
    setBusy(false);
  }
  return <Button {...button} busy={busy} onClick={run} />;
}
