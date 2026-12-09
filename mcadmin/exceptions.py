class ExitSignal(SystemExit):
    code = 1


class SIGHUPSignal(SystemExit):
    code = 2


class McServerWebadminRuntimeError(Exception):
    pass


class McServerWebadminError(Exception):
    """An error caused by the request, its message is shown to the user"""


class NotFoundError(McServerWebadminError):
    pass


class InvalidError(McServerWebadminError):
    pass


class ForbiddenError(McServerWebadminError):
    pass


class ConflictError(McServerWebadminError):
    pass
