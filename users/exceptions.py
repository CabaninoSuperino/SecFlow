class UserDomainError(Exception):
    pass


class DuplicateUserError(UserDomainError):
    pass


class InvalidCurrentPasswordError(UserDomainError):
    pass
