"""Login and refresh-token rotation with reuse detection.

Rotation: every refresh returns a new pair and blacklists the submitted refresh token.
Reuse: presenting a refresh token that is already blacklisted means it may have been
stolen, so every session for that user is revoked.
"""

from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken, UntypedToken

from infrastructure.errors import DomainError

from .models import User
from .services import revoke_all_sessions


class InvalidCredentials(DomainError):
    status_code = 401
    code = "INVALID_CREDENTIALS"
    default_message = "Email or password is incorrect."


class TokenInvalid(DomainError):
    status_code = 401
    code = "TOKEN_INVALID"
    default_message = "Token is invalid, expired or already used."


def issue_pair(user: User) -> dict[str, str]:
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def login(*, email: str, password: str, request=None) -> dict[str, str]:
    user = authenticate(request, email=email.strip().lower(), password=password)
    if user is None or not user.is_active:
        raise InvalidCredentials()
    return issue_pair(user)


def _blacklisted_jti_owner(raw: str):
    """If raw is a correctly signed, unexpired refresh token that is blacklisted, return its
    user id. Signature and expiry are still verified, so forged tokens revoke nothing."""
    try:
        untyped = UntypedToken(raw)
    except TokenError:
        return None
    if untyped.get(api_settings.TOKEN_TYPE_CLAIM) != "refresh":
        return None
    jti = untyped.get(api_settings.JTI_CLAIM)
    if jti and BlacklistedToken.objects.filter(token__jti=jti).exists():
        return untyped.get(api_settings.USER_ID_CLAIM)
    return None


def rotate(raw_refresh: str) -> dict[str, str]:
    try:
        old = RefreshToken(raw_refresh)  # verifies signature, expiry and blacklist
    except TokenError:
        owner = _blacklisted_jti_owner(raw_refresh)
        if owner is not None:
            revoke_all_sessions(owner)
        raise TokenInvalid() from None

    user_id = old.payload.get(api_settings.USER_ID_CLAIM)
    user = User.objects.filter(id=user_id, is_active=True).first()
    if user is None:
        raise TokenInvalid()

    # Two concurrent refreshes with the same token: exactly one creates the blacklist row.
    # The other is treated as reuse.
    try:
        with transaction.atomic():
            _, created = old.blacklist()
    except IntegrityError:
        created = False
    if not created:
        revoke_all_sessions(user.id)
        raise TokenInvalid()
    return issue_pair(user)


def logout(raw_refresh: str, user: User) -> None:
    try:
        token = RefreshToken(raw_refresh)
    except TokenError:
        raise TokenInvalid() from None
    if str(token.payload.get(api_settings.USER_ID_CLAIM)) != str(user.id):
        raise TokenInvalid()
    token.blacklist()
