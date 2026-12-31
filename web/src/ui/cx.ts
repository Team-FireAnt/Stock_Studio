/** 클래스 이름을 잇는다. 거짓인 것은 뺀다. cx(styles.row, on && styles.on, className) */
export const cx = (...names: (string | false | null | undefined)[]): string => names.filter(Boolean).join(' ');
