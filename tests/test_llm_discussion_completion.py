"""A long model fragment must not become a final manuscript Discussion."""
import asyncio

import pytest

from communication.llm_enhancer import generate_discussion_llm


EVIDENCE = [{"tool": "demo", "description": "bounded calculation", "result": "value=1.0"}]
DISCUSSION = (
    "**Finite-range interpretation.** The result reports value=1.0 directly from "
    "the supplied evidence. It supports a bounded computational observation "
    "rather than a novelty claim. Independent replication remains necessary "
    "because the calculation uses one method and does not cover all possible systems."
)
FRAGMENT = "Let me carefully analyze the evidence and write the discussion.\n\n" + DISCUSSION


class _SequenceClient:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]


@pytest.fixture
def no_retry_sleep(monkeypatch):
    async def no_sleep(_seconds):
        pass

    monkeypatch.setattr(asyncio, "sleep", no_sleep)


@pytest.mark.parametrize("metadata", [
    {"done": True, "done_reason": "length"},
    {"done_reason": "length"},
    {"done": False},
    {"done": False, "done_reason": "stop"},
])
@pytest.mark.parametrize("message_field", ["content", "thinking"])
async def test_long_unfinished_discussion_falls_back_after_one_retry(no_retry_sleep, metadata, message_field):
    client = _SequenceClient([{**metadata, "message": {message_field: FRAGMENT}, "eval_count": 5000}])

    result = await generate_discussion_llm("physics", "finite chain", EVIDENCE, client=client, model="fake")

    assert result is None, "a token-limited or unfinished fragment became final Discussion prose"
    assert len(client.calls) == 2
    assert all(call["think"] is False and call["max_tokens"] == 2048 for call in client.calls)


async def test_truncated_attempt_can_retry_with_complete_discussion(no_retry_sleep):
    client = _SequenceClient([
        {"done": True, "done_reason": "length", "message": {"content": FRAGMENT}},
        {"done": True, "done_reason": "stop", "message": {"content": DISCUSSION}},
    ])

    result = await generate_discussion_llm("physics", "finite chain", EVIDENCE, client=client, model="fake")

    assert result == DISCUSSION
    assert len(client.calls) == 2


@pytest.mark.parametrize("metadata", [{}, {"done": True}, {"done": True, "done_reason": "stop"}])
async def test_complete_and_legacy_responses_remain_compatible(no_retry_sleep, metadata):
    client = _SequenceClient([{**metadata, "message": {"content": DISCUSSION}}])

    result = await generate_discussion_llm("physics", "finite chain", EVIDENCE, client=client, model="fake")

    assert result == DISCUSSION
    assert len(client.calls) == 1
