import factory
from django.contrib.auth.hashers import make_password
from factory.django import DjangoModelFactory

from organizations.models import Membership, Organization
from organizations.services import create_organization
from users.models import User


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda number: f'user-{number}')
    email = factory.LazyAttribute(lambda user: f'{user.username}@example.com')
    password = factory.LazyFunction(lambda: make_password('test-password'))


class OrganizationFactory(DjangoModelFactory):
    class Meta:
        model = Organization

    name = factory.Sequence(lambda number: f'Organization {number}')
    slug = factory.Sequence(lambda number: f'organization-{number}')
    created_by = factory.SubFactory(UserFactory)

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        return create_organization(
            user=kwargs.pop('created_by'),
            name=kwargs.pop('name'),
            slug=kwargs.pop('slug', None),
        )


class MembershipFactory(DjangoModelFactory):
    class Meta:
        model = Membership

    organization = factory.SubFactory(OrganizationFactory)
    user = factory.SubFactory(UserFactory)
    role = Membership.Role.VIEWER
    is_active = True
