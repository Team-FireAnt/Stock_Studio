import { Segmented } from '../Segmented';
import styles from './Desk.module.css';
import { BAR, type Group, type Rules } from './tree';
import { frame, type Box } from './layout';

export interface TabBarProps {
  group: Group;
  rules: Rules;
  /** 묶음의 자리. 없으면 위에서부터 차례로 놓인다 */
  at?: Box;
  onShow: (name: string) => void;
}

/** 한자리를 함께 쓰는 패널 가운데 볼 것을 고른다 */
export const TabBar = ({ group: { tabs, shown }, rules, at, onShow }: TabBarProps) => (
  <div className={styles.tabs} style={at && frame({ ...at, h: BAR })}>
    <Segmented
      label="이 자리에서 볼 패널" wide value={shown} onChange={onShow}
      options={tabs.map((name) => ({ value: name, label: rules[name]!.label }))}
    />
  </div>
);
