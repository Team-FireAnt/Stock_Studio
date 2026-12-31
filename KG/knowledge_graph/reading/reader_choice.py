"""누가 기사를 읽을지 고른다."""

from knowledge_graph.errors import GraphError
from knowledge_graph.parameters import Parameters
from knowledge_graph.reading.article_reader import ArticleReader
from knowledge_graph.reading.claude_reader import (
    CLAUDE_MODELS,
    ClaudeReader,
    create_claude_client,
)
from knowledge_graph.reading.fixed_rule_reader import FixedRuleReader
from knowledge_graph.reading.stored_answers import StoredAnswerReader
from knowledge_graph.settings import read_claude_key
from knowledge_graph.sources.sample_source import SampleData, read_sample


def choose_reader(
    is_sample: bool, is_asking: bool, parameters: Parameters
) -> ArticleReader:
    """`is_asking`이면 답이 없는 것을 Claude에게 새로 묻는다. 돈이 든다."""
    if is_sample:
        return create_sample_reader(read_sample())
    key = read_claude_key() if is_asking else None
    if is_asking and key is None:
        raise GraphError(
            "environment: expected ANTHROPIC_API_KEY for --ask "
            "but it is empty"
        )
    return create_reader(key, parameters)


def create_reader(key: str | None, parameters: Parameters) -> ArticleReader:
    """열쇠가 있으면 Claude에게 묻고, 없으면 받아 둔 답만 쓴다."""
    if key is None:
        return StoredAnswerReader(CLAUDE_MODELS)
    client = create_claude_client(key, parameters)
    return ClaudeReader(client, parameters.reader_max_tokens)


def create_sample_reader(sample: SampleData) -> FixedRuleReader:
    """AI가 아니라 정해 둔 규칙이다. 지어낸 기사를 읽을 때만 쓴다."""
    themes = dict.fromkeys(item.theme_name for item in sample.theme_members)
    companies = [company.name for company in sample.companies]
    return FixedRuleReader(companies, list(themes))
