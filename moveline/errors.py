"""A single exception type for expected business and validation failures."""


class ServiceError(Exception):
    """An expected failure with a stable machine-readable code.

    code     -- stable identifier the agent can branch on (e.g. "slot_full")
    message  -- short, customer-safe sentence the agent can paraphrase
    status   -- HTTP status the API layer should return
    """

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
