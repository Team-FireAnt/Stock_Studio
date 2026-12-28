import type { Diagnostic, TextEdit } from '../api/types';
import { Button, cx, Icon } from '../ui';
import { applyEdits } from './edits';
import styles from './Problems.module.css';

interface Props {
  problems: readonly Diagnostic[];
  /** 지금 코드. onChange 와 함께 주면 고치기 버튼이 나온다 */
  source?: string;
  onChange?: (source: string) => void;
  /** 지금 코드에서 찾은 문제인지. 아니면 고칠 자리가 어긋나 있어서 고치기 버튼을 감춘다 */
  settled: boolean;
  /** 코드의 그 줄로 가기. 없으면 줄 번호만 적는다 */
  onLine?: (line: number) => void;
  /** 아이콘을 뺀다. 이미 실패 표시가 붙은 검사 밑에 놓을 때 쓴다 */
  bare?: boolean;
}

/** 컴파일러가 찾은 오류와 경고: 무엇이 잘못됐고, 어디이고, 어떻게 고치는지 */
export function Problems({ problems, source, onChange, settled, onLine, bare }: Props) {
  const canFix = onChange && source !== undefined && settled;
  const onFix = canFix ? (edits: TextEdit[]) => onChange(applyEdits(source, edits)) : undefined;
  return problems.map((d) => (
    <Problem key={`${d.code} ${d.span.start} ${d.span.end}`} problem={d} {...{ onFix, onLine, bare }} />
  ));
}

interface ProblemProps extends Pick<Props, 'onLine' | 'bare'> {
  problem: Diagnostic;
  onFix?: (edits: TextEdit[]) => void;
}

function Problem({ problem, onFix, onLine, bare }: ProblemProps) {
  const { severity, message, hint, span, related, fixes } = problem;
  const line = `코드 ${span.line}번째 줄`;
  return (
    <div className={cx(styles.problem, styles[severity])}>
      {!bare && <Icon name="warning" size={18} label={severity === 'error' ? '오류' : '경고'} />}
      <div className={styles.text}>
        <p className={styles.message}>{message}</p>
        {hint && <p>{hint}</p>}
        {related.map((r) => (
          <p key={r.span.start}>{`${r.span.line}행: ${r.message}`}</p>
        ))}
        <div className={styles.actions}>
          {onFix && fixes.map((fix) => (
            <Button key={fix.label} size="s" kind="primary" onClick={() => onFix(fix.edits)}>
              {fix.label}
            </Button>
          ))}
          {onLine ? (
            <Button size="s" kind="quiet" icon="code" onClick={() => onLine(span.line)}>
              {line} 보기
            </Button>
          ) : (
            <span className={styles.line}>{line}</span>
          )}
        </div>
      </div>
    </div>
  );
}
