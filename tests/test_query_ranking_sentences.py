from __future__ import annotations

from agent_mem_bridge.query import build_match_query, is_sentence_query


def test_match_query_drops_function_words_but_keeps_all_stopword_queries() -> None:
    assert (
        build_match_query("When did Caroline go to the support group?") == '"Caroline" OR "go" OR "support" OR "group"'
    )
    assert build_match_query("what is this") == '"what" OR "is" OR "this"'


def test_sentence_queries_are_told_apart_from_keyword_lookups() -> None:
    assert is_sentence_query("Why did we pick SQLite for the store?")
    assert not is_sentence_query("SQLite WAL")
    assert not is_sentence_query("checkout lifecycle fixture highrank")
