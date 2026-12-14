from app.services.assistant_prompt_service import (
    AssistantPromptService,
)


def test_system_prompt_is_not_empty():

    prompt = AssistantPromptService().build_system_prompt()

    assert isinstance(prompt, str)
    assert len(prompt) > 100


def test_system_prompt_defines_aura_identity():

    prompt = AssistantPromptService().build_system_prompt()

    assert "Eres AURA" in prompt


def test_system_prompt_restricts_action_claims():

    prompt = AssistantPromptService().build_system_prompt()

    assert "No afirmes haber creado" in prompt
    assert "No afirmes haber enviado" in prompt


def test_system_prompt_defines_memory_constraints():

    prompt = AssistantPromptService().build_system_prompt()

    assert "No inventes preferencias ni recuerdos" in prompt