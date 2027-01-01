class LabError(Exception):
    """A problem to show to the user as one clear line."""


class ApprovalError(LabError):
    """An approval rule would have been broken."""


class ProviderBlocked(LabError):
    """Policy does not allow this provider."""


class ProviderError(LabError):
    """The provider failed in a way that retrying will not fix."""


class QuotaExceeded(ProviderError):
    """A free quota is used up. Never retried automatically."""


class TransientProviderError(ProviderError):
    """The provider failed in a way that may pass: timeouts, busy servers."""
