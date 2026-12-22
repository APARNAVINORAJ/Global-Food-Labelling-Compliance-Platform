class IntegrationModelUnavailableError(Exception):
    """Raised when the AI provider cannot complete an operation."""


class IntegrationRetrievalUnavailableError(Exception):
    """Raised when regulatory evidence cannot be retrieved."""
