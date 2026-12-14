"""A command's refusal: the orchestrator gets ok false and these words."""


class CommandError(Exception):
    def __init__(self, msg, **extra):
        super().__init__(msg)
        self.extra = extra
