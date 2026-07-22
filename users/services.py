from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction

from .exceptions import DuplicateUserError, InvalidCurrentPasswordError
from .models import User


@transaction.atomic
def register_user(
    *,
    username: str,
    email: str,
    password: str,
    first_name: str = '',
    last_name: str = '',
) -> User:
    normalized_email = email.strip().lower()
    if User.objects.filter(username=username).exists():
        raise DuplicateUserError('A user with these credentials already exists.')
    if User.objects.filter(email__iexact=normalized_email).exists():
        raise DuplicateUserError('A user with these credentials already exists.')

    candidate = User(
        username=username,
        email=normalized_email,
        first_name=first_name,
        last_name=last_name,
    )
    validate_password(password, user=candidate)
    try:
        with transaction.atomic():
            return User.objects.create_user(
                username=username,
                email=normalized_email,
                password=password,
                first_name=first_name,
                last_name=last_name,
            )
    except IntegrityError as error:
        raise DuplicateUserError(
            'A user with these credentials already exists.'
        ) from error


@transaction.atomic
def change_user_password(
    *,
    user: User,
    current_password: str,
    new_password: str,
) -> User:
    locked_user = User.objects.select_for_update().get(pk=user.pk)
    if not locked_user.check_password(current_password):
        raise InvalidCurrentPasswordError('The current password is invalid.')
    validate_password(new_password, user=locked_user)
    locked_user.set_password(new_password)
    locked_user.save(update_fields=('password',))
    return locked_user


def password_validation_messages(error: DjangoValidationError) -> list[str]:
    return list(error.messages)
