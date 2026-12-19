class ToolError(Exception):
    """Raised by tools; becomes {"ok": false, "error": {...}}."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message
