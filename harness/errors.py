class ApprovalError(Exception):
    """This decision does not match an action that is waiting for approval."""


class BadReplyError(Exception):
    """The LLM answered, but we cannot use the answer. The message says why."""
