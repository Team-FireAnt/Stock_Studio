"""사람이 적거나 고친 JSON 파일을 읽는다."""

from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from knowledge_graph.errors import GraphError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def read_people_file[Shape](
    path: Path, adapter: TypeAdapter[Shape], expected: str
) -> Shape:
    """칸이 틀렸으면 어느 칸인지 알린다. `expected`는 무엇이어야 하는지다."""
    try:
        return adapter.validate_json(path.read_bytes())
    except FileNotFoundError as error:
        raise GraphError(f"{path}: expected {expected} but no file") from error
    except ValidationError as error:
        places = [
            f"{'.'.join(map(str, item['loc'])) or 'file'}: {item['msg']}"
            for item in error.errors()
        ]
        shown = "; ".join(places[:_SHOWN_COUNT])
        raise GraphError(
            f"{path}: expected {expected} but got {shown}"
        ) from error


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SHOWN_COUNT = 5
