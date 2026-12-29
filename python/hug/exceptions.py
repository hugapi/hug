"""Structured validation failures for direct calls to schema adapters."""


class InvalidTypeData(ValueError):
    def __init__(self, message, reasons=None):
        super().__init__(message)
        self.message = message
        self.reasons = reasons
