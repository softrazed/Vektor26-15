import json

import httpx
import pytest
from fastapi import HTTPException

from kapustochka.chat import patrick_reply


@pytest.fixture
def llm_config(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-token")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.example.test/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")


def test_patrick_receives_history_and_selected_synthetic_context(llm_config, monkeypatch):
    action = {"id": "first", "title": "Проверить акцию"}
    history = [{"role": "assistant", "content": "Добрый день!", "id": 1}]
    marketplace = {"source": "file", "orders": 3}

    def post(url, *, headers, timeout, **kwargs):
        assert url == "https://llm.example.test/v1/chat/completions"
        assert headers == {"Authorization": "Bearer test-token"}
        assert timeout > 0
        payload = kwargs["json"]
        assert payload["model"] == "test-model"
        system, last_reply, question = payload["messages"]
        assert system["role"] == "system"
        assert last_reply == {"role": "assistant", "content": "Добрый день!"}
        assert question["role"] == "user"
        context, _, user_text = question["content"].partition("\n\nВопрос: ")
        assert user_text == "Почему акция первая?"
        assert json.loads(context.removeprefix("Контекст кабинета: ")) == {
            "contains_synthetic_data": True,
            "today": [action],
            "selected_action": action,
            "svoe_rodnoe": marketplace,
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "  Старт завтра.  "}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("kapustochka.chat.httpx.post", post)

    assert (
        patrick_reply("Почему акция первая?", [action], action, history, True, marketplace)
        == "Старт завтра."
    )


def test_unconfigured_chat_returns_service_unavailable(llm_config, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY")

    with pytest.raises(HTTPException) as error:
        patrick_reply("Вопрос", [], None, [], False)

    assert error.value.status_code == 503


@pytest.mark.parametrize(
    ("status", "payload"),
    [
        (429, {"error": "upstream detail"}),
        (200, {"choices": []}),
        (200, {"choices": [{"message": {"content": "  "}}]}),
    ],
    ids=["http-error", "missing-choice", "blank-answer"],
)
def test_unusable_patrick_responses_return_a_retryable_error(
    llm_config, monkeypatch, status, payload
):
    def post(url, **kwargs):
        return httpx.Response(status, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr("kapustochka.chat.httpx.post", post)

    with pytest.raises(HTTPException) as error:
        patrick_reply("Вопрос", [], None, [], False)

    assert error.value.status_code == 502
    assert "Попробуйте ещё раз" in error.value.detail
    assert "upstream detail" not in error.value.detail
