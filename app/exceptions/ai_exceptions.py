class AIServiceError(Exception):
    pass


class LLMServiceError(AIServiceError):
    pass


class LLMConfigurationError(LLMServiceError):
    pass


class LLMAuthenticationError(LLMServiceError):
    pass


class LLMRateLimitError(LLMServiceError):
    pass


class LLMConnectionError(LLMServiceError):
    pass


class LLMTimeoutError(LLMServiceError):
    pass


class LLMResponseError(LLMServiceError):
    pass