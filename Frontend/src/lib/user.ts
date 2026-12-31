import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router";
import { api, onLoginRequired } from "./api";
import { forget, invalidate } from "./query";
import { createStore, useStore } from "./store";
import type { User } from "./types";

/** undefined는 아직 모름, null은 로그인하지 않음. */
export const currentUser = createStore<User | null | undefined>(undefined);
export const userProblem = createStore<unknown>(null);

/** 로그인한 사람의 것을 담은 주소. 로그아웃하면 화면에서 지운다. */
const OWNED = ["/api/strategies", "/api/backtests", "/api/live", "/api/account", "/api/orders", "/api/constitution",
  "/api/connection", "/api/watchlist", "/api/alerts", "/api/share", "/api/community"];
const isOwned = (key: string) => OWNED.some((path) => key.startsWith(path)) && !key.startsWith("/api/strategies/examples");

export async function loadUser(): Promise<void> {
  try {
    const answer = await api.get<{ user: User | null }>("/api/me");
    userProblem.set(null);
    signedIn(answer.user);
  } catch (error) {
    userProblem.set(error);
    if (currentUser.get() === undefined) currentUser.set(null);
  }
}

export function signedIn(user: User | null): void {
  const before = currentUser.get();
  currentUser.set(user);
  if (before?.id === user?.id) return;
  if (before) forget(isOwned);
  else invalidate(isOwned);
}

export async function logOut(): Promise<void> {
  await api.post("/api/auth/logout");
  signedIn(null);
}

onLoginRequired(() => {
  if (currentUser.get()) signedIn(null);
});

export const useUser = () => useStore(currentUser);

/** 스스로 누르지 않았는데 로그인 화면으로 보낸 까닭. 로그인 화면이 한 문장으로 알린다. */
export interface SentToLogin {
  sentFor: "page" | "action";
}

const AUTH_PAGES = ["/login", "/signup"];

/** 로그인하고 나면 지금 보던 화면으로 돌아오는 로그인 화면의 주소(FE-ACCT-12). */
export function loginPath({ pathname, search }: { pathname: string; search: string }): string {
  const next = AUTH_PAGES.includes(pathname) ? new URLSearchParams(search).get("next") : pathname + search;
  return next ? `/login?next=${encodeURIComponent(next)}` : "/login";
}

export const useLoginPath = (): string => loginPath(useLocation());

/** 로그인이 필요한 일을 하기 전에 부른다. 로그인하지 않았으면 로그인 화면으로 보내고 false를 준다(FE-ACCT-12). */
export function useRequireLogin(): () => boolean {
  const navigate = useNavigate();
  const login = useLoginPath();
  return useCallback(() => {
    if (currentUser.get()) return true;
    void navigate(login, { state: { sentFor: "action" } satisfies SentToLogin });
    return false;
  }, [navigate, login]);
}

/** 로그인한 뒤 돌아갈 곳. 다른 사이트로 보내는 주소는 받지 않는다. 브라우저가 읽는 그대로 풀어 보고 가린다. */
export function safeNext(next: string | null): string {
  const here = "http://here.invalid";
  try {
    const url = new URL(next ?? "/", here);
    const path = url.pathname + url.search + url.hash;
    return url.origin === here && !path.startsWith("//") ? path : "/";
  } catch {
    return "/";
  }
}
