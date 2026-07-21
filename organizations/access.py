from collections.abc import Iterable

from users.models import User

from .models import Membership, Organization


def get_active_membership(
    *,
    organization: Organization,
    user: User,
    for_update: bool = False,
) -> Membership | None:
    queryset = Membership.objects
    if for_update:
        queryset = queryset.select_for_update()
    return queryset.filter(
        organization=organization,
        user=user,
        is_active=True,
    ).first()


def active_membership_has_role(
    *,
    organization: Organization,
    user: User,
    roles: Iterable[str],
    for_update: bool = False,
) -> bool:
    membership = get_active_membership(
        organization=organization,
        user=user,
        for_update=for_update,
    )
    return membership is not None and membership.role in roles
