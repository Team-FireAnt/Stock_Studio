/** Stock Studio 의 표시. 코드의 꺾쇠 사이에 봉 하나가 있다. public/icon.svg 와 같은 그림이다 */
export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg
      aria-hidden width={size} height={size} viewBox="0 0 24 24"
      fill="none" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round"
    >
      <rect width="24" height="24" rx="6.5" fill="var(--ink)" />
      <g stroke="var(--on-ink)">
        <path d="M7.6 8.6L4.4 12l3.2 3.4M16.4 8.6l3.2 3.4-3.2 3.4" />
        <path d="M12 5.4v13.2" strokeWidth={1.5} />
      </g>
      <rect x="10.2" y="8.2" width="3.6" height="7.6" rx="1.2" fill="var(--on-ink)" />
    </svg>
  );
}
