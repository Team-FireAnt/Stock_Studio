import { useEffect, useRef, useState, type FormEvent, type HTMLInputAutoCompleteAttribute, type ReactNode } from "react";
import { Navigate, useLocation, useNavigate, useSearchParams } from "react-router";
import { Link } from "@/components/link";
import { api, ApiError, reasonOf } from "@/lib/api";
import { createSavedStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { User } from "@/lib/types";
import { safeNext, signedIn, useUser, type SentToLogin } from "@/lib/user";
import "./auth.css";

const PASSWORD_MIN = 8;
const PASSWORD_MAX = 200;
const NICKNAME_MAX = 20;
const RESEND_WAIT = 30;
const WHY_LOGIN = { page: "이 화면은 로그인한 뒤에 볼 수 있어요.", action: "그 일은 로그인한 뒤에 할 수 있어요." };

/** 로그인, 가입, 비밀번호 찾기, 메일의 링크를 누른 화면(FE-ACCT-01, 11). 비밀번호는 서버로만 보낸다. */
export default function AuthPage({ mode }: { mode: "login" | "signup" }) {
  const [search] = useSearchParams();
  const user = useUser();
  const next = search.get("next");
  const verify = search.get("verify");
  const reset = search.get("reset");
  if (user && !verify && !reset) return <Navigate replace to={safeNext(next)} />;
  return (
    <div className="page auth-page">
      <section className="card auth-card">
        {verify ? <Verify token={verify} /> : reset ? <Reset token={reset} /> : mode === "signup" ? <Signup next={next} /> : search.has("forgot") ? <Forgot next={next} /> : <Login next={next} />}
      </section>
    </div>
  );
}

/** 메일의 링크는 새 창에서 열려 돌아갈 곳을 모른다. 메일을 기다리는 이 브라우저에 적어 두었다가, 링크로 로그인하면 그곳으로 간다(FE-ACCT-12). */
const afterMail = createSavedStore<string | null>("auth:next", null);

function useReturn(): () => Promise<void> {
  const navigate = useNavigate();
  return async () => {
    const next = afterMail.get();
    afterMail.set(null);
    await navigate(safeNext(next), { replace: true });
  };
}

const withNext = (path: string, next: string | null) => (next ? `${path}${path.includes("?") ? "&" : "?"}next=${encodeURIComponent(next)}` : path);

/** 양식 하나를 보내고 까닭을 보여 준다. */
function useSend() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<{ code: string; text: string } | null>(null);
  const send = async (work: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (error) {
      setProblem({ code: error instanceof ApiError ? error.code : "", text: reasonOf(error) });
    } finally {
      setBusy(false);
    }
  };
  return { busy, problem, send };
}

function Field({ label, type = "text", value, onChange, auto, first, hint, min, max }: {
  label: string; type?: "text" | "email" | "password"; value: string; onChange: (value: string) => void; auto: HTMLInputAutoCompleteAttribute; first?: boolean; hint?: string; min?: number; max?: number;
}) {
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (first) input.current?.focus();
  }, [first]);
  return (
    <label className="field">
      <span className="label">{label}{hint && <small> {hint}</small>}</span>
      <input ref={input} className="input" type={type} required autoComplete={auto} minLength={min} maxLength={max} value={value} spellCheck={false} autoCapitalize="none" onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}

function Form({ title, about, children, button, busy, problem, extra, onSubmit }: {
  title: string; about?: ReactNode; children?: ReactNode; button: string; busy: boolean; problem: ReactNode; extra?: ReactNode; onSubmit: () => void;
}) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit();
  };
  return (
    <form onSubmit={submit}>
      <h1>{title}</h1>
      {about && <p className="soft">{about}</p>}
      {children}
      {problem && <div className="notice bad" role="alert">{problem}</div>}
      <button type="submit" className="button primary large wide" disabled={busy}>{busy ? "잠시만 기다려 주세요" : button}</button>
      {extra && <div className="auth-extra">{extra}</div>}
    </form>
  );
}

function Login({ next }: { next: string | null }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, problem, send } = useSend();
  const why = (useLocation().state as SentToLogin | null)?.sentFor;
  if (sent) return <MailSent email={email} kind="verify" next={next} />;
  return (
    <Form
      title="로그인" about={why && WHY_LOGIN[why]} button="로그인" busy={busy}
      problem={problem && (
        <>
          <span>{problem.text}</span>
          {problem.code === "not_verified" && <button type="button" className="text-button" onClick={() => void send(async () => { await api.post("/api/auth/resend", { email }); setSent(true); })}>확인 메일 다시 받기</button>}
        </>
      )}
      extra={<><Link to={withNext("/login?forgot=1", next)}>비밀번호를 잊었어요</Link><Link to={withNext("/signup", next)}>가입하기</Link></>}
      onSubmit={() => void send(async () => signedIn((await api.post<{ user: User }>("/api/auth/login", { email, password })).user))}
    >
      <Field label="이메일" type="email" auto="username" first value={email} onChange={setEmail} />
      <Field label="비밀번호" type="password" auto="current-password" max={PASSWORD_MAX} value={password} onChange={setPassword} />
    </Form>
  );
}

function Signup({ next }: { next: string | null }) {
  const [nickname, setNickname] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, problem, send } = useSend();
  if (sent) return <MailSent email={email} kind="verify" next={next} />;
  return (
    <Form
      title="가입하기" about="가입하면 모의 계좌로 바로 시작해요. 실제 주문은 나가지 않아요." button="가입하기" busy={busy} problem={problem?.text}
      extra={<><span className="muted">이미 가입했나요?</span><Link to={withNext("/login", next)}>로그인</Link></>}
      onSubmit={() => void send(async () => { await api.post("/api/auth/signup", { email, password, nickname: nickname.trim() }); setPassword(""); setSent(true); })}
    >
      <Field label="이메일" type="email" auto="username" first value={email} onChange={setEmail} />
      <Field label="비밀번호" hint={`${PASSWORD_MIN}자부터`} type="password" auto="new-password" min={PASSWORD_MIN} max={PASSWORD_MAX} value={password} onChange={setPassword} />
      <Field label="별명" hint={`${NICKNAME_MAX}자까지. 커뮤니티에 이 이름으로 나와요`} auto="nickname" max={NICKNAME_MAX} value={nickname} onChange={setNickname} />
    </Form>
  );
}

function Forgot({ next }: { next: string | null }) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, problem, send } = useSend();
  if (sent) return <MailSent email={email} kind="reset" next={next} />;
  return (
    <Form
      title="비밀번호 찾기" about="가입한 메일 주소를 적으면 새 비밀번호를 정하는 링크를 보내요." button="메일 받기" busy={busy} problem={problem?.text}
      extra={<Link to={withNext("/login", next)}>로그인으로 돌아가기</Link>}
      onSubmit={() => void send(async () => { await api.post("/api/auth/forgot", { email }); setSent(true); })}
    >
      <Field label="이메일" type="email" auto="username" first value={email} onChange={setEmail} />
    </Form>
  );
}

/** 메일을 보낸 뒤. 가입한 주소인지는 알려 주지 않는다. */
function MailSent({ email, kind, next }: { email: string; kind: "verify" | "reset"; next: string | null }) {
  const [wait, setWait] = useState(RESEND_WAIT);
  const { busy, problem, send } = useSend();
  useEffect(() => afterMail.set(next), [next]);
  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait(wait - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);
  return (
    <div className="mail-sent">
      <h1>메일을 확인해 주세요</h1>
      <p className="soft">
        {kind === "verify" ? <><b>{email}</b> 주소로 링크를 보냈어요. 24시간 안에 누르면 가입이 끝나요.</> : <><b>{email}</b> 주소로 가입했다면 링크를 받았을 거예요. 1시간 안에 눌러 새 비밀번호를 정해 주세요.</>}
      </p>
      <p className="muted small-text">메일이 보이지 않으면 스팸함도 봐 주세요.</p>
      {problem && <p className="notice bad" role="alert">{problem.text}</p>}
      <button type="button" className="button wide" disabled={wait > 0 || busy} onClick={() => void send(async () => { await api.post(kind === "verify" ? "/api/auth/resend" : "/api/auth/forgot", { email }); setWait(RESEND_WAIT); showToast("메일을 다시 보냈어요.", "good"); })}>
        메일 다시 받기{wait > 0 && ` (${wait}초 뒤)`}
      </button>
      <div className="auth-extra"><Link to={withNext("/login", next)}>로그인으로 돌아가기</Link></div>
    </div>
  );
}

/** 오래됐거나 이미 쓴 링크. 다시 눌러도 같은 답이라 누를 단추를 남기지 않는다. */
function OldLink({ reason, children }: { reason: string; children: ReactNode }) {
  return (
    <div className="mail-sent">
      <h1>이 링크는 쓸 수 없어요</h1>
      <p className="soft" role="alert">{reason}</p>
      {children}
    </div>
  );
}

/** 메일의 링크를 눌렀다. 누를 때만 보내서, 링크를 미리 여는 메일 프로그램이 토큰을 써 버리지 않게 한다. */
function Verify({ token }: { token: string }) {
  const goBack = useReturn();
  const { busy, problem, send } = useSend();
  const finish = () => send(async () => {
    const { user } = await api.post<{ user: User }>("/api/auth/verify", { token });
    signedIn(user);
    showToast(`${user.nickname}님, 가입이 끝났어요. 모의 계좌를 열어 두었어요.`, "good");
    await goBack();
  });
  if (problem?.code === "bad_token") {
    return (
      <OldLink reason={problem.text}>
        <Link className="button primary large wide" to="/login">로그인</Link>
        <div className="auth-extra"><Link to="/signup">다시 가입하기</Link></div>
      </OldLink>
    );
  }
  return (
    <Form
      title="가입을 마칠게요" about="메일 주소를 확인했어요. 단추를 누르면 가입이 끝나고 로그인돼요." button="가입 마치기" busy={busy} problem={problem?.text} onSubmit={() => void finish()}
    />
  );
}

function Reset({ token }: { token: string }) {
  const goBack = useReturn();
  const [password, setPassword] = useState("");
  const { busy, problem, send } = useSend();
  const finish = () => send(async () => {
    const { user } = await api.post<{ user: User }>("/api/auth/reset", { token, password });
    signedIn(user);
    showToast("새 비밀번호로 바꿨어요. 다른 곳의 로그인은 모두 끊었어요.", "good");
    await goBack();
  });
  if (problem?.code === "bad_token") {
    return (
      <OldLink reason={problem.text}>
        <Link className="button primary large wide" to="/login?forgot=1">비밀번호 찾기</Link>
        <div className="auth-extra"><Link to="/login">로그인으로 돌아가기</Link></div>
      </OldLink>
    );
  }
  return (
    <Form title="새 비밀번호 정하기" button="바꾸고 로그인" busy={busy} problem={problem?.text} onSubmit={() => void finish()}>
      <Field label="새 비밀번호" hint={`${PASSWORD_MIN}자부터`} type="password" auto="new-password" first min={PASSWORD_MIN} max={PASSWORD_MAX} value={password} onChange={setPassword} />
    </Form>
  );
}
