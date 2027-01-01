import type { ButtonHTMLAttributes, MouseEvent, ReactNode } from "react";
import { useMatch, useNavigate } from "react-router";

// 다른 화면이나 바깥 글로 가는 것을 단추로 만든다. 마우스를 올려도 브라우저가 창 아래에 주소를 띄우지 않는다.
// 화면 읽기 프로그램에는 링크로 알리고, 새 탭으로 여는 것(Cmd·Ctrl+클릭, 가운데 단추)은 그대로 된다.

type Rest = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "type" | "className" | "children">;
const inNewTab = (event: MouseEvent) => event.metaKey || event.ctrlKey || event.button === 1;
const openTab = (address: string) => window.open(address, "_blank", "noopener,noreferrer");

function useGo(to: string, onClick: Rest["onClick"]) {
  const navigate = useNavigate();
  return (event: MouseEvent<HTMLButtonElement>) => {
    if (event.button === 1) event.preventDefault();
    else onClick?.(event);
    if (event.defaultPrevented && event.button !== 1) return;
    if (inNewTab(event)) openTab(to);
    else void navigate(to);
  };
}

export function Link({ to, className, children, onClick, ...rest }: Rest & { to: string; className?: string; children?: ReactNode }) {
  const go = useGo(to, onClick);
  return <button type="button" role="link" className={className} onClick={go} onAuxClick={go} {...rest}>{children}</button>;
}

/** 지금 그 화면에 있으면 `isActive`가 참이다. */
export function NavLink({ to, end = false, className, children, onClick, ...rest }: Rest & {
  to: string; end?: boolean; className: (state: { isActive: boolean }) => string; children?: ReactNode;
}) {
  const isActive = useMatch({ path: to, end }) !== null;
  const go = useGo(to, onClick);
  return <button type="button" role="link" aria-current={isActive ? "page" : undefined} className={className({ isActive })} onClick={go} onAuxClick={go} {...rest}>{children}</button>;
}

/** 바깥 글(뉴스, 공시, 회사 홈페이지)은 늘 새 탭으로 연다. */
export function OutLink({ href, className, children, ...rest }: Rest & { href: string; className?: string; children?: ReactNode }) {
  return <button type="button" role="link" className={className} onClick={() => openTab(href)} {...rest}>{children}</button>;
}
