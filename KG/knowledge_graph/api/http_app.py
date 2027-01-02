"""HTTP와 WebSocket으로 답한다.

주소는 docs/interfaces.md 6장과 관계 명세 10절이고, 답의 모양은 shapes.py에만
있다. 여기서는 주소를 잇고 실패를 알리기만 한다.
"""

import logging

from fastapi import APIRouter, FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from knowledge_graph.api import shapes
from knowledge_graph.api.graph_answers import (
    answer_live,
    create_graph_answers,
)
from knowledge_graph.api.numbered_route import create_numbered_route
from knowledge_graph.api.relation_answers import create_relation_answers
from knowledge_graph.api.service import GraphService
from knowledge_graph.errors import GraphBehindError, QuestionError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_app(service: GraphService) -> FastAPI:
    app = FastAPI(title="Stock Studio 관계 API", docs_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=_GZIP_MIN_BYTES)
    _add_error_handlers(app)
    _add_health(app, service)
    answers = {
        **create_relation_answers(service),
        **create_graph_answers(service),
    }
    router = APIRouter(route_class=create_numbered_route(service))
    for path, answer in answers.items():
        router.get(path)(answer)
    app.include_router(router)
    _add_live(app, service)
    return app


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
_GZIP_MIN_BYTES = 1_000


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(QuestionError)
    async def answer_question_error(
        request: Request, error: QuestionError
    ) -> JSONResponse:
        _LOGGER.info("http %s: %s", request.url.path, error)
        return _create_bad_request([error.name])

    @app.exception_handler(GraphBehindError)
    async def answer_behind(
        request: Request, error: GraphBehindError
    ) -> JSONResponse:
        _LOGGER.warning("http %s: %s", request.url.path, error)
        message = (
            "새로 바뀐 관계를 아직 받고 있습니다. 잠시 뒤에 다시 해 주세요."
        )
        return _create_error(503, "graph_behind", message)

    @app.exception_handler(RequestValidationError)
    async def answer_bad_request(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        return _create_bad_request(
            [str(item["loc"][-1]) for item in error.errors()]
        )

    @app.exception_handler(HTTPException)
    async def answer_http_error(
        request: Request, error: HTTPException
    ) -> JSONResponse:
        code = "not_found" if error.status_code == 404 else "bad_request"
        return _create_error(error.status_code, code, "없는 주소입니다.")


def _create_bad_request(names: list[str]) -> JSONResponse:
    listed = ", ".join(names)
    message = f"다음 값을 다시 확인해 주세요: {listed}"
    return _create_error(400, "bad_request", message)


def _create_error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(shapes.create_error(code, message), status)


def _add_health(app: FastAPI, service: GraphService) -> None:
    @app.get("/health")
    async def answer_health() -> shapes.Shape:
        last_change = service.graph.last_change
        return shapes.create_health(service.is_connected, last_change)


def _add_live(app: FastAPI, service: GraphService) -> None:
    @app.websocket("/graph/live")
    async def answer_socket(socket: WebSocket) -> None:
        await answer_live(service, socket)
