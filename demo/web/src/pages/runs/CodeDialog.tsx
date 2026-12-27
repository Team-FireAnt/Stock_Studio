import { Suspense } from 'react';
import type { Run } from '../../api/types';
import { lazyFile } from '../../shell/lazyFile';
import { strategies } from '../../state/strategies';
import { ButtonLink, Dialog, Skeleton } from '../../ui';
import styles from './CodeDialog.module.css';

const CodeEditor = lazyFile(async () => ({ default: (await import('../../editor/CodeEditor')).CodeEditor }));

export interface CodeDialogProps {
  run: Run;
  /** 보여 줄 줄. 0 이면 처음부터, null 이면 닫혀 있다 */
  line: number | null;
  onClose: () => void;
}

const NOTE: Record<Run['mode'], string> = {
  paper: '전략을 켤 때의 코드예요. 그 뒤에 고친 것은 다시 켜야 쓰여요.',
  replay: '재생을 시작할 때의 코드예요. 그 뒤에 고친 것은 다시 재생해야 쓰여요.',
};

/** 이 실행이 돌리고 있는 코드. 시작한 뒤에 전략을 고쳐도 여기는 바뀌지 않는다. */
export function CodeDialog({ run, line, onClose }: CodeDialogProps) {
  const kept = strategies.use().data?.some((s) => s.id === run.strategy_id); // 그 뒤에 지웠으면 고치러 갈 곳이 없다
  return (
    <Dialog
      open={line !== null} onClose={onClose} title={run.name} size="l"
      footer={kept && <ButtonLink to={`/strategies/${run.strategy_id}`}>전략 고치러 가기</ButtonLink>}
    >
      <p className={styles.note}>{NOTE[run.mode]}</p>
      <div className={styles.code}>
        <Suspense fallback={<Skeleton height="100%" />}>
          <CodeEditor source={run.source} readOnly cursorLine={line || null} />
        </Suspense>
      </div>
    </Dialog>
  );
}
