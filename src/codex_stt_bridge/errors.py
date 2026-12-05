"""Safe bridge failures and their stable CLI diagnostic categories."""


class TranscriptionError(RuntimeError):
    """A safe, user-facing transcription failure."""

    def __init__(self, message: str, *, kind: str = "backend") -> None:
        super().__init__(message)
        self.kind = kind
