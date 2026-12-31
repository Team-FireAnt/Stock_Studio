"""beyond4j. 그래프를 메모리에 올려 두고 답하는 서버.

`python -m knowledge_graph.graph_server`

화면과 다른 서버에는 HTTP로, Alchemy VM에는 TCP로 답한다. 처음 켤 때 DB가
없으면 켜지지 않는다. 빈 채로 "없음"이라고 답하면 안 되기 때문이다.
"""

import asyncio
import logging
import signal
from functools import partial

import uvicorn

from knowledge_graph.api.http_app import create_app
from knowledge_graph.api.line_protocol import answer_lines
from knowledge_graph.api.service import GraphService
from knowledge_graph.prices.clickhouse_prices import ClickhousePrices
from knowledge_graph.settings import (
    ServerAddress,
    load_environment,
    read_clickhouse_settings,
    read_database_url,
    read_http_address,
    read_line_address,
)


async def serve(
    service: GraphService, http: ServerAddress, line: ServerAddress
) -> None:
    """Ctrl+C나 종료 신호를 받으면 돌아온다."""
    await service.open()
    line_server = await asyncio.start_server(
        partial(answer_lines, service), line.host, line.port
    )
    http_server = uvicorn.Server(
        uvicorn.Config(
            create_app(service),
            host=http.host,
            port=http.port,
            log_level="warning",
        )
    )
    # uvicorn은 다 멈춘 뒤에 받은 신호를 한 번 더 낸다. 거기서 죽지 않고 닫을
    # 것을 닫는다
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, signal.SIG_IGN)
    async with line_server, asyncio.TaskGroup() as tasks:
        tasks.create_task(service.follow())
        await http_server.serve()
        service.stop()
    await service.close()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    load_environment()
    prices = ClickhousePrices(read_clickhouse_settings())
    service = GraphService(read_database_url(), prices)
    http, line = read_http_address(), read_line_address()
    logging.info(
        "graph server: http %d, tcp %d, last change %d",
        http.port,
        line.port,
        service.graph.last_change,
    )
    asyncio.run(serve(service, http, line))


if __name__ == "__main__":
    main()
