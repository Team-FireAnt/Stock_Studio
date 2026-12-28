import { Suspense, useState } from 'react';
import type { Backtest } from '../../api/types';
import { lazyFile } from '../../shell/lazyFile';
import { Button, Dialog, Segmented, Skeleton } from '../../ui';
import { CodeDiff } from './CodeDiff';
import s from './CodeDialog.module.css';

/** 편집기는 무거워서 코드를 열 때 불러온다 */
const CodeEditor = lazyFile(async () => ({ default: (await import('../../editor/CodeEditor')).CodeEditor }));

export interface CodeDialogProps {
  backtest: Backtest;
  /** 같은 전략의 지금 코드. 지웠으면 undefined */
  current: string | undefined;
  open: boolean;
  onClose: () => void;
}

/** 이 결과를 낸 코드. 그 뒤에 전략을 고쳤으면 무엇이 달라졌는지도 보여 준다 */
export function CodeDialog({ backtest, current, open, onClose }: CodeDialogProps) {
  const [view, setView] = useState<'ran' | 'diff'>('ran');
  const changed = current !== undefined && current !== backtest.source;
  return (
    <Dialog open={open} onClose={onClose} size="l" title="이 결과를 낸 코드" footer={<Button onClick={onClose}>닫기</Button>}>
      {changed && (
        <Segmented
          label="볼 코드" size="s" value={view} onChange={setView} className={s.pick}
          options={[{ value: 'ran', label: '돌린 코드' }, { value: 'diff', label: '지금 코드와 달라진 곳' }]}
        />
      )}
      <div className={s.code}>
        {changed && view === 'diff' ? (
          <CodeDiff before={backtest.source} now={current} />
        ) : (
          <Suspense fallback={<Skeleton height="100%" />}>
            <CodeEditor source={backtest.source} readOnly />
          </Suspense>
        )}
      </div>
    </Dialog>
  );
}
