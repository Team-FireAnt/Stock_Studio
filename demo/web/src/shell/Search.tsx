import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { useNavigate } from 'react-router';
import { useApi } from '../api/client';
import type { Ranking, StockRef } from '../api/types';
import { addRecentSearch, clearRecentSearches, useRecentSearches } from '../state/recent';
import { closeSearch, openSearch, useSearch, type SearchRequest } from '../state/search';
import { useStatus } from '../state/status';
import { useStock } from '../state/stock';
import { useStockSearch } from '../state/stockSearch';
import { Button, Empty, ErrorBox, Icon, IconButton } from '../ui';
import { SearchChoice, SearchRow } from './SearchRow';
import styles from './Search.module.css';

/** 어느 화면에서나 "/" 로 여는 종목 검색. pickStock() 으로 열면 종목을 고르는 창이 된다 */
export function Search() {
  const request = useSearch();
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (!request) ref.current?.close();
    else if (!ref.current?.open) ref.current?.showModal();
  }, [request]);

  useEffect(() => {
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || !(e.target instanceof HTMLElement)) return;
      const typing = e.target.isContentEditable || e.target.closest('input, textarea, select');
      if (typing || document.querySelector('dialog[open]')) return;
      e.preventDefault();
      openSearch();
    }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  return (
    <dialog
      ref={ref} aria-label={request?.title} className={styles.dialog}
      onClose={() => closeSearch()} onMouseDown={(e) => e.target === e.currentTarget && closeSearch()}
    >
      {request && <Palette request={request} />}
    </dialog>
  );
}

function Palette({ request: { title, pick, unquoted } }: { request: SearchRequest }) {
  const navigate = useNavigate();
  const [text, setText] = useState('');
  const q = text.trim();
  const { q: foundFor, items, error, retry } = useStockSearch(q);
  const fresh = foundFor === q;
  const input = useRef<HTMLInputElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const [entered, setEntered] = useState(false); // 결과가 오기 전에 Enter 를 눌렀다

  function choose(stock: StockRef) {
    addRecentSearch(stock);
    if (!pick) void navigate(`/stock/${stock.symbol}`);
    closeSearch(stock);
  }
  // 결과를 기다리지 않고 Enter 를 누르면, 앞 검색어의 결과가 아니라 지금 검색어의 첫 결과를 연다
  const first = items.find((item) => unquoted || item.has_data);
  useEffect(() => {
    if (!entered || !fresh) return;
    setEntered(false);
    if (first) choose(first);
  }, [entered, fresh]);

  /** 위아래 화살표로 입력 칸과 결과(또는 최근 검색)를 오간다. 거기에서 글자를 치면 입력 칸으로 돌아간다 */
  function onKeyDown(e: KeyboardEvent<HTMLElement>) {
    if (e.nativeEvent.isComposing) return;
    const rows = [...(body.current?.querySelectorAll<HTMLElement>('[data-row]') ?? [])];
    const at = rows.indexOf(e.target as HTMLElement);
    const types = !e.metaKey && !e.ctrlKey && !e.altKey && (e.key === 'Backspace' || /^\S$/u.test(e.key));
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const to = at + (e.key === 'ArrowDown' ? 1 : -1);
      if (to < 0) input.current?.focus();
      else rows[to]?.focus();
    } else if (e.key === 'Enter' && e.target === input.current && q) {
      e.preventDefault();
      setEntered(true);
    } else if (at >= 0 && types) {
      input.current?.focus();
    }
  }

  return (
    <div className={styles.palette} onKeyDown={onKeyDown}>
      <div className={styles.head}>
        <Icon name="search" />
        <input
          ref={input} type="text" autoFocus autoComplete="off" spellCheck={false} enterKeyHint="search"
          aria-label={title} placeholder={pick ? title : '종목 이름, 초성, 코드'} value={text}
          onChange={(e) => {
            setText(e.target.value);
            setEntered(false);
          }}
        />
        <IconButton icon="close" label="닫기" size="s" onClick={() => closeSearch()} />
      </div>
      <p role="status" className="sr-only">
        {q && fresh && !error && `검색 결과 ${items.length}개`}
      </p>
      <div ref={body} className={styles.body}>
        {!q ? (
          <Start pick={pick !== null} unquoted={unquoted} choose={choose} />
        ) : error && fresh ? (
          <ErrorBox error={error} onRetry={retry} />
        ) : items.length > 0 ? (
          <ul className={styles.list}>
            {items.map((item) => (
              <SearchRow
                key={item.symbol} item={item} first={item === first} pick={pick !== null} choose={choose}
                disabled={!unquoted && !item.has_data}
              />
            ))}
          </ul>
        ) : (
          fresh && <Empty title={`"${q}"에 맞는 종목이 없어요`} text="이름의 일부나 초성, 여섯 자리 종목 코드로 찾아보세요." />
        )}
      </div>
      <Hints pick={pick !== null} />
    </div>
  );
}

const SUGGESTED = 5;

/** 아무것도 치지 않았을 때. 최근 검색과, 많이 거래된 종목을 보여 준다. 시세가 몇 종목뿐이면 그 종목이 모두 나온다 */
function Start({ pick, unquoted, choose }: { pick: boolean; unquoted: boolean; choose: (stock: StockRef) => void }) {
  const recent = useRecentSearches();
  const { data, loading } = useApi<Ranking>(`/ranking?sort=value&limit=${SUGGESTED}`);
  if (!recent.length && !data?.rows.length)
    return loading ? null : (
      <Empty icon="search" title="어떤 종목을 찾으세요?" text="이름, 초성(ㅅㅅㅈㅈ), 종목 코드(005930)로 찾을 수 있어요." />
    );
  return (
    <>
      {recent.length > 0 && (
        <section className={styles.recent}>
          <div className={styles.recentHead}>
            <h2>최근 검색</h2>
            <Button kind="quiet" size="s" onClick={clearRecentSearches}>
              모두 지우기
            </Button>
          </div>
          <div className={styles.chips}>
            {recent.map((stock) => (
              <Recent key={stock.symbol} stock={stock} pick={pick} unquoted={unquoted} choose={choose} />
            ))}
          </div>
        </section>
      )}
      {!!data?.rows.length && (
        <section className={styles.busy}>
          <h2>{data.total > data.rows.length ? '거래대금이 많은 종목' : '시세가 있는 종목'}</h2>
          <ul className={styles.list}>
            {data.rows.map((row) => (
              <SearchRow key={row.symbol} item={{ ...row, has_data: true }} pick={pick} choose={choose} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/** 전에 찾은 종목. 시세가 있는 종목만 고르는 창이면 시세가 없는 것은 누를 수 없다 */
function Recent({ stock, unquoted, ...rest }: { stock: StockRef; pick: boolean; unquoted: boolean; choose: (stock: StockRef) => void }) {
  const silent = useStock(unquoted ? null : stock.symbol).data?.has_data === false;
  return (
    <SearchChoice stock={stock} disabled={silent} className={styles.chip} {...rest}>
      {stock.name}
    </SearchChoice>
  );
}

function Hints({ pick }: { pick: boolean }) {
  const label = useStatus()?.label;
  return (
    <div className={styles.hints}>
      <span className={styles.keys} aria-hidden>
        <kbd>↑ ↓</kbd> 옮기기 <kbd>Enter</kbd> {pick ? '고르기' : '열기'} <kbd>Esc</kbd> 닫기
      </span>
      <span>{label}</span>
    </div>
  );
}
