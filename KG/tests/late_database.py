"""서버 하나가 DB의 바뀐 것을 늦게 받게 한다.

서버와 DB 사이에서 말을 그대로 전하다가, 시키면 새 줄을 받는 연결만 붙잡거나
모든 연결을 끊는다. 글자를 읽는 연결은 붙잡지 않는다.
"""

import socket
import threading
from contextlib import suppress
from urllib.parse import urlsplit, urlunsplit

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class LateDatabase:
    """`url`로 붙은 서버에만 걸린다. 쓴 쪽이 닫는다."""

    def __init__(self, url: str) -> None:
        self._parts = urlsplit(url)
        self._is_moving = threading.Event()
        self._is_moving.set()
        self._is_cut = False
        self._opened: list[socket.socket] = []
        self._listener = socket.create_server(("127.0.0.1", 0))
        _start(self._accept)

    @property
    def url(self) -> str:
        """비밀번호가 들어 있다. 화면에 찍지 않는다."""
        account = self._parts.netloc.rpartition("@")[0]
        port = self._listener.getsockname()[1]
        address = f"{account}@127.0.0.1:{port}"
        return urlunsplit(self._parts._replace(netloc=address))

    def hold(self) -> None:
        """새 줄을 받는 연결만 멈춘다. 끊기지는 않는다."""
        self._is_moving.clear()

    def release(self) -> None:
        self._is_moving.set()

    def cut(self) -> None:
        """다시 잇게 할 때까지 새 연결도 받지 않는다."""
        self._is_cut = True
        opened, self._opened = self._opened, []
        for one in opened:
            _close(one)

    def restore(self) -> None:
        self._is_cut = False

    def close(self) -> None:
        self.release()
        self.cut()
        _close(self._listener)

    def _accept(self) -> None:
        # 닫으면 기다리던 accept가 OSError를 낸다
        with suppress(OSError):
            while True:
                server, _ = self._listener.accept()
                if self._is_cut:
                    _close(server)
                else:
                    self._join(server)

    def _join(self, server: socket.socket) -> None:
        database = socket.create_connection(
            (self._parts.hostname, self._parts.port)
        )
        self._opened += [server, database]
        is_news = threading.Event()
        _start(self._pass_questions, server, database, is_news)
        _start(self._pass_answers, database, server, is_news)

    def _pass_questions(
        self,
        server: socket.socket,
        database: socket.socket,
        is_news: threading.Event,
    ) -> None:
        with suppress(OSError):
            while data := server.recv(_SIZE):
                if _LISTEN in data:
                    is_news.set()
                database.sendall(data)
        _close(database)

    def _pass_answers(
        self,
        database: socket.socket,
        server: socket.socket,
        is_news: threading.Event,
    ) -> None:
        with suppress(OSError):
            while data := database.recv(_SIZE):
                if is_news.is_set():
                    self._is_moving.wait()
                server.sendall(data)
        _close(server)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SIZE = 65_536
_LISTEN = b"LISTEN knowledge_graph_changes"


def _start(work, *arguments: object) -> None:
    threading.Thread(target=work, args=arguments, daemon=True).start()


def _close(one: socket.socket) -> None:
    """다른 쪽에서 읽고 있어도 바로 깨어나게 끊고 닫는다."""
    with suppress(OSError):
        one.shutdown(socket.SHUT_RDWR)
    one.close()
