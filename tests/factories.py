"""Factory Boy factories for test data generation."""

import factory
from faker import Faker

fake = Faker()


# Factories will be added as models are created in subsequent phases
# Example structure:
#
# class UserFactory(factory.alchemy.SQLAlchemyModelFactory):
#     class Meta:
#         model = User
#         sqlalchemy_session = None
#         sqlalchemy_session_persistence = "commit"
#
#     email = factory.LazyAttribute(lambda _: fake.email())
#     name = factory.LazyAttribute(lambda _: fake.name())
