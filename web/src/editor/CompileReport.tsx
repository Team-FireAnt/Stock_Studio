import { Fragment } from 'react';
import type { CompileOut } from '../api/types';
import { cx, ErrorBox, Icon, Skeleton, type IconName } from '../ui';
import { isBlank } from './cards';
import { checked, type Checked } from './checks';
import styles from './CompileReport.module.css';
import { Problems } from './Problems';
import type { Compiled } from './useCompile';

export interface CompileReportProps {
  /** useCompile 의 결과. 아직 없으면 null */
  result: (CompileOut & Partial<Compiled>) | null;
  /** 지금 코드. onChange 와 함께 주면 고치기 버튼이 나온다 */
  source?: string;
  onChange?: (source: string) => void;
  /** 코드의 그 줄로 가기 */
  onLine?: (line: number) => void;
  /** 컴파일을 부탁하지 못한 까닭과 다시 시도 */
  error?: string | null;
  retry?: () => void;
}

const STATE = {
  pass: ['check', '통과'],
  fail: ['close', '고쳐야 해요'],
  wait: ['minus', '아직 검사하지 못했어요'],
} as const satisfies Record<string, [IconName, string]>;
const stateOf = ({ check }: Checked) => (check.ok === null ? 'wait' : check.ok ? 'pass' : 'fail');

/** 검사의 결과. 모두 통과하면 한 줄로 줄어든다 */
export function CompileReport({ result, source, onChange, onLine, error, retry }: CompileReportProps) {
  /** 지금 코드의 결과인지 */
  const settled = source === undefined || (result?.source ?? source) === source;
  // 새 답을 기다리는 동안에는 앞의 결과를 두지만, 답을 못 받았으면 앞의 결과를 지금 코드의 것처럼 보여 주지 않는다
  if (error && !(result && settled)) return <ErrorBox error={error} onRetry={retry} />;
  if (!result) return <Skeleton height={24} width={220} />;
  const code = source ?? result.source;
  if (code !== undefined && isBlank(code))
    return <p className={styles.quiet}>코드를 쓰면 문법과 단위를 검사해요.</p>;

  const { checks, warnings } = checked(result);
  const failed = checks.filter((c) => stateOf(c) === 'fail');
  const count = failed.reduce((n, c) => n + Math.max(1, c.problems.length), 0);
  const shared = { source, onChange, settled, onLine };

  return (
    <div className={cx(styles.report, !settled && styles.waiting)}>
      {failed.length > 0 ? (
        <>
          <p className={styles.title} aria-live="polite">
            검사 {checks.length}가지 · 고칠 곳 {count}곳
          </p>
          <ul className={styles.checks}>
            {[...failed, ...checks.filter((c) => !failed.includes(c))].map((c) => {
              const [icon, word] = STATE[stateOf(c)];
              return (
                <li key={c.check.id} className={cx(styles.check, styles[stateOf(c)])}>
                  <div className={styles.name}>
                    <Icon name={icon} size={18} label={word} />
                    {c.check.label}
                  </div>
                  <Problems problems={c.problems} bare {...shared} />
                  {stateOf(c) === 'fail' && !c.problems.length && <p>{c.check.detail}</p>}
                </li>
              );
            })}
          </ul>
        </>
      ) : (
        <details className={styles.passed}>
          <summary>
            <Icon name="check" size={18} />
            {checks.length > 1 ? `검사 ${checks.length}가지를 모두 통과했어요` : '검사를 통과했어요'}
            <Icon name="chevron-down" size={16} />
          </summary>
          <dl>
            {checks.map(({ check }) => (
              <Fragment key={check.id}>
                <dt>{check.label}</dt>
                <dd>{check.detail || '통과'}</dd>
              </Fragment>
            ))}
          </dl>
        </details>
      )}
      <Problems problems={warnings} {...shared} />
    </div>
  );
}
