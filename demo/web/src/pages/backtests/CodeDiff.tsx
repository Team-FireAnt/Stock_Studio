import { useMemo } from 'react';
import { compareLines, foldSame } from './lines';
import s from './CodeDiff.module.css';

const SIGN = { same: '', removed: '−', added: '+' } as const;
const WORD = { same: '', removed: '빠진 줄', added: '더해진 줄' } as const;

/** 들여쓴 빈칸에는 줄을 긋지 않는다 */
function Removed({ text }: { text: string }) {
  const code = text.trimStart();
  return <>{text.slice(0, text.length - code.length)}<del>{code || ' '}</del></>;
}

/** 두 코드에서 달라진 줄. 같은 줄은 앞뒤로 조금만 남기고 접는다 */
export function CodeDiff({ before, now }: { before: string; now: string }) {
  const rows = useMemo(() => foldSame(compareLines(before, now)), [before, now]);
  return (
    <div className={s.scroll} tabIndex={0} role="group" aria-label="달라진 코드">
      <table className={s.diff}>
        <tbody>
          {rows.map((row, i) =>
            typeof row === 'number' ? (
              <tr key={i} className={s.fold}>
                <td colSpan={3}>같은 {row}줄</td>
              </tr>
            ) : (
              <tr key={i} data-kind={row.kind}>
                <td className={s.no}>{row.after ?? row.before}</td>
                <td className={s.sign}>
                  <span aria-hidden>{SIGN[row.kind]}</span>
                  <span className="sr-only">{WORD[row.kind]}</span>
                </td>
                <td>{row.kind === 'removed' ? <Removed text={row.text} /> : row.text || ' '}</td>
              </tr>
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}
