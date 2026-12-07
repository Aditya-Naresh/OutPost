from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from infrastructure.errors import Conflict, ValidationFailed

from .models import User


def register_user(*, email: str, password: str, display_name: str) -> User:
    email = email.strip().lower()
    if User.objects.filter(email=email).exists():
        raise Conflict("An account with this email already exists.", code="EMAIL_TAKEN")
    candidate = User(email=email, display_name=display_name)
    try:
        validate_password(password, user=candidate)
    except DjangoValidationError as exc:
        raise ValidationFailed(details={"password": list(exc.messages)}) from None
    try:
        with transaction.atomic():
            return User.objects.create_user(email, password, display_name)
    except IntegrityError:
        # Lost a race with a concurrent registration for the same email.
        raise Conflict("An account with this email already exists.", code="EMAIL_TAKEN") from None


def update_profile(user: User, *, display_name: str | None = None) -> User:
    if display_name is not None:
        user.display_name = display_name
        user.save(update_fields=["display_name"])
    return user


def revoke_all_sessions(user_id) -> int:
    """Blacklist every outstanding refresh token for the user. Used on refresh-token reuse."""
    tokens = OutstandingToken.objects.filter(user_id=user_id, blacklistedtoken__isnull=True)
    count = 0
    for token in tokens:
        _, created = BlacklistedToken.objects.get_or_create(token=token)
        count += int(created)
    return count
