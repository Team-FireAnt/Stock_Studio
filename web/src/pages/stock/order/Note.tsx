import { Icon, type IconName } from '../../../ui';
import styles from './Note.module.css';

/** 호가 단위에 맞지 않거나 상한가와 하한가를 벗어난 가격을 고친 뒤에 하는 말 */
export const FIXED = '주문할 수 있는 가격으로 고쳤어요. 확인하고 다시 눌러 주세요';

export interface NoteProps {
  text: string;
  /** calm 지금은 할 수 없는 까닭, warn 고쳐야 할 것, answer 버튼을 누른 답이라 화면 낭독기가 바로 읽는 것 */
  tone: 'calm' | 'warn' | 'answer';
  icon?: IconName;
}

/** 버튼 바로 위에 적는 까닭 */
export const Note = ({ text, tone, icon = tone === 'calm' ? 'info' : 'warning' }: NoteProps) => (
  <p className={styles.note} role={tone === 'answer' ? 'alert' : undefined} data-tone={tone}>
    <Icon name={icon} size={16} />
    {text}
  </p>
);
