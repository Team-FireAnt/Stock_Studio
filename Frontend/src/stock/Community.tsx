import { useEffect, useState } from "react";
import { Icon } from "@/components/Icon";
import { classes, confirmAction, Problem, Segmented, Skeleton } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { agoLabel, momentLabel } from "@/lib/clock";
import { number } from "@/lib/format";
import { invalidate, useQuery } from "@/lib/query";
import { showToast } from "@/lib/toast";
import type { CommunityComment, CommunityPost } from "@/lib/types";
import { useRequireLogin } from "@/lib/user";
import { watchCommunity } from "@/lib/user-socket";

// 종목마다 있는 의견(FE-STOCK-11).

const POST_LIMIT = 1000;
const COMMENT_LIMIT = 300;
type Sort = "latest" | "popular";
interface Posts { posts: CommunityPost[]; more: boolean }

function useWatch(code: string) {
  useEffect(() => watchCommunity(code, (change) => {
    invalidate((key) => key.startsWith(`/api/community/${code}/posts`) || key === `/api/community/posts/${change.post_id}/comments`);
  }), [code]);
}

function Write({ code, compact }: { code: string; compact?: boolean }) {
  const requireLogin = useRequireLogin();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    if (!text.trim() || busy || !requireLogin()) return;
    setBusy(true);
    try {
      await api.post(`/api/community/${code}/posts`, { text: text.trim() });
      setText("");
      invalidate((key) => key.startsWith(`/api/community/${code}/posts`));
    } catch (error) {
      showToast(reasonOf(error), "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className={classes("write", compact && "compact")} onSubmit={(event) => { event.preventDefault(); void send(); }}>
      {compact
        ? <input className="input outline" value={text} maxLength={POST_LIMIT} placeholder="의견 남기기" aria-label="의견" onChange={(event) => setText(event.target.value)} />
        : <textarea className="textarea" rows={3} value={text} maxLength={POST_LIMIT} placeholder="이 종목에 대한 의견을 남겨요" aria-label="의견" onChange={(event) => setText(event.target.value)} />}
      <div className="row">
        {!compact && <span className="muted small-text grow">{number(text.length)} / {number(POST_LIMIT)}자</span>}
        <button type="submit" className={classes("button", !compact && "primary")} disabled={busy || !text.trim()}>등록</button>
      </div>
    </form>
  );
}

const NOTICE = "여기 의견은 투자 조언이 아니에요. 이 서버를 여는 사람은 모두 글을 볼 수 있어요.";

export function CommunityPanel({ code, onAll }: { code: string; onAll: () => void }) {
  useWatch(code);
  const query = useQuery<Posts>(`/api/community/${code}/posts?sort=latest&limit=10`, () => api.get<Posts>(`/api/community/${code}/posts`, { sort: "latest", limit: 10 }));
  return (
    <div className="stat-panel">
      <div className="panel-head"><h2>커뮤니티</h2><span className="grow" /><button type="button" className="text-button" onClick={onAll}>모두 보기</button></div>
      <Write code={code} compact />
      <div className="panel-scroll">
        {!query.data ? (query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <Skeleton rows={3} height={40} />)
          : query.data.posts.length === 0 ? <div className="empty"><strong>아직 의견이 없어요</strong></div>
            : <ul className="posts small">{query.data.posts.map((post) => <Post key={post.id} post={post} compact />)}</ul>}
        <p className="muted small-text community-note">{NOTICE}</p>
      </div>
    </div>
  );
}

export function CommunityTab({ code }: { code: string }) {
  useWatch(code);
  const [sort, setSort] = useState<Sort>("latest");
  const [limit, setLimit] = useState(20);
  const query = useQuery<Posts>(`/api/community/${code}/posts?sort=${sort}&limit=${limit}`, () => api.get<Posts>(`/api/community/${code}/posts`, { sort, limit }));
  const [last, setLast] = useState<Posts | null>(null);
  useEffect(() => {
    if (query.data) setLast(query.data);
  }, [query.data]);
  const answer = query.data ?? last;
  return (
    <section className="card card-pad community-tab">
      <p className="muted">{NOTICE}</p>
      <Write code={code} />
      <Segmented label="차례" value={sort} onChange={setSort} options={[{ value: "latest", label: "최신순" }, { value: "popular", label: "인기순" }]} />
      {!answer ? (query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <Skeleton rows={4} height={56} />)
        : answer.posts.length === 0 ? <div className="empty"><strong>아직 의견이 없어요</strong><span>첫 의견을 남겨 보세요.</span></div>
          : <ul className="posts">{answer.posts.map((post) => <Post key={post.id} post={post} />)}</ul>}
      {answer?.more && <button type="button" className="button wide" disabled={query.loading} onClick={() => setLimit((now) => Math.min(100, now + 20))}>더 보기</button>}
    </section>
  );
}

function Post({ post, compact }: { post: CommunityPost; compact?: boolean }) {
  const requireLogin = useRequireLogin();
  const [open, setOpen] = useState(false);
  const [liked, setLiked] = useState<{ liked: boolean; likes: number } | null>(null);
  useEffect(() => setLiked(null), [post.liked, post.likes]);
  const now = liked ?? post;
  const like = async () => {
    if (!requireLogin()) return;
    const next = !now.liked;
    setLiked({ liked: next, likes: now.likes + (next ? 1 : -1) });
    try {
      await api.put(`/api/community/posts/${post.id}/like`, { liked: next });
    } catch (error) {
      setLiked(null);
      showToast(reasonOf(error), "bad");
    }
  };
  const remove = async () => {
    if (!await confirmAction({ title: "의견을 지울까요?", body: "달린 댓글도 함께 사라지고, 되돌릴 수 없어요.", yes: "지우기", danger: true })) return;
    try {
      await api.delete(`/api/community/posts/${post.id}`);
      invalidate((key) => key.startsWith(`/api/community/${post.code}/posts`));
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  };
  return (
    <li className="post">
      <div className="post-head"><b>{post.author}</b><time className="muted" title={momentLabel(post.t)}>{agoLabel(post.t)}</time><span className="grow" />{post.mine && !compact && <button type="button" className="text-button" onClick={() => void remove()}>지우기</button>}</div>
      <p>{post.text}</p>
      <div className="post-foot">
        <button type="button" aria-pressed={now.liked} aria-label={`좋아요 ${now.likes}`} onClick={() => void like()}><Icon name="heart" size={16} fill={now.liked ? "currentColor" : "none"} /> {number(now.likes)}</button>
        {!compact ? <button type="button" aria-expanded={open} onClick={() => setOpen((before) => !before)}><Icon name="comment" size={16} /> 댓글 {number(post.comments)}</button> : <span><Icon name="comment" size={16} /> {number(post.comments)}</span>}
      </div>
      {open && <Comments post={post} />}
    </li>
  );
}

function Comments({ post }: { post: CommunityPost }) {
  const requireLogin = useRequireLogin();
  const path = `/api/community/posts/${post.id}/comments`;
  const query = useQuery<{ comments: CommunityComment[] }>(path, () => api.get<{ comments: CommunityComment[] }>(path));
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = () => invalidate((key) => key === path || key.startsWith(`/api/community/${post.code}/posts`));
  const send = async () => {
    if (!text.trim() || busy || !requireLogin()) return;
    setBusy(true);
    try {
      await api.post(path, { text: text.trim() });
      setText("");
      refresh();
    } catch (error) {
      showToast(reasonOf(error), "bad");
    } finally {
      setBusy(false);
    }
  };
  const remove = async (comment: CommunityComment) => {
    try {
      await api.delete(`/api/community/comments/${comment.id}`);
      refresh();
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  };
  return (
    <div className="comments">
      {!query.data ? (query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <Skeleton rows={2} />) : (
        <ul>
          {query.data.comments.map((comment) => (
            <li key={comment.id}>
              <div className="post-head"><b>{comment.author}</b><time className="muted">{agoLabel(comment.t)}</time><span className="grow" />{comment.mine && <button type="button" className="text-button" onClick={() => void remove(comment)}>지우기</button>}</div>
              <p>{comment.text}</p>
            </li>
          ))}
        </ul>
      )}
      <form className="row" onSubmit={(event) => { event.preventDefault(); void send(); }}>
        <input className="input" value={text} maxLength={COMMENT_LIMIT} placeholder="댓글 남기기 (300자까지)" aria-label="댓글" onChange={(event) => setText(event.target.value)} />
        <button type="submit" className="button" disabled={busy || !text.trim()}>등록</button>
      </form>
    </div>
  );
}
