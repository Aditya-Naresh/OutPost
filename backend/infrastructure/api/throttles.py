from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class RegisterThrottle(AnonRateThrottle):
    """Per-IP limit on account creation."""

    scope = "register"


class LoginThrottle(AnonRateThrottle):
    """Per-IP limit on password logins. Applies to correct and wrong passwords alike."""

    scope = "login"


class TokenRefreshThrottle(AnonRateThrottle):
    scope = "token_refresh"


class SyncThrottle(UserRateThrottle):
    scope = "sync"


class WsTicketThrottle(UserRateThrottle):
    scope = "ws_ticket"


class InvitationThrottle(UserRateThrottle):
    scope = "invitations"
