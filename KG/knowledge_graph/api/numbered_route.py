"""서버가 여러 대여도 이미 본 것보다 옛 답을 주지 않는다 (검증 10).

답의 머리말에 몇 번까지 넣은 그래프인지 적고, 그 번호를 들고 온 물음에는
거기까지 따라간 뒤에 답한다. 번호가 없으면 가진 것으로 바로 답한다.
"""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.routing import APIRoute

from knowledge_graph.api.questions import GRAPH_NUMBER, read_graph_number
from knowledge_graph.api.service import GraphService


def create_numbered_route(service: GraphService) -> type[APIRoute]:
    class NumberedRoute(APIRoute):
        def get_route_handler(
            self,
        ) -> Callable[[Request], Coroutine[Any, Any, Response]]:
            answer = super().get_route_handler()

            async def answer_with_number(request: Request) -> Response:
                await service.wait_number(read_graph_number(request.headers))
                response = await answer(request)
                # 답을 만드는 동안에도 그래프는 바뀐다. 먼저 읽어 두면 답에 든
                # 것보다 작은 번호를 줄 수 있어 다 만든 뒤에 읽는다
                number = service.graph.last_change
                response.headers[GRAPH_NUMBER] = str(number)
                return response

            return answer_with_number

    return NumberedRoute
