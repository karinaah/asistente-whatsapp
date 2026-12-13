from app.models.llm import LLMMessage, LLMRequest
from app.services.mock_llm_service import MockLLMService


def test_mock_generates_response():

    service = MockLLMService()

    response = service.generate(
        LLMRequest(
            messages=[
                LLMMessage(
                    role="user",
                    content="Hola AURA",
                )
            ]
        )
    )

    assert response.provider == "mock"
    assert response.model == "mock-llm"
    assert response.content
    assert response.finish_reason == "stop"


def test_mock_does_not_consume_tokens():

    response = MockLLMService().generate(
        LLMRequest(
            messages=[
                LLMMessage(
                    role="user",
                    content="Hola",
                )
            ]
        )
    )

    assert response.usage is not None
    assert response.usage.total_tokens == 0
    assert response.latency_seconds == 0


def test_mock_without_user_message():

    response = MockLLMService().generate(
        LLMRequest(
            messages=[
                LLMMessage(
                    role="system",
                    content="Eres AURA",
                )
            ]
        )
    )

    assert response.content == (
        "No encontré un mensaje del usuario."
    )