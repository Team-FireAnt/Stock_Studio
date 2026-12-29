/** 전략의 실행 상황. run 을 비우면 켜 둔 것이나 마지막으로 켰던 것이다 */
export const livePath = (strategy: number, run?: number) => `/strategies/${strategy}/live${run === undefined ? '' : `/${run}`}`;
