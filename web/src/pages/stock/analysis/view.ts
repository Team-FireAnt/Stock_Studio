/** 주소에 남기는 것. 주소를 보내면 받은 사람도 같은 관계를 본다 */
export interface View {
  /** 고른 점의 id. 없으면 첫 관계를 보여 준다 */
  see: string | null;
}

export const readView = (params: URLSearchParams): View => ({ see: params.get('see') });

/** 처음 값과 같은 것은 적지 않아 주소를 짧게 둔다 */
export function writeView({ see }: View): URLSearchParams {
  const params = new URLSearchParams();
  if (see) params.set('see', see);
  return params;
}
