from pyapp.core import models
from pyapp.core.db import query as q


def get_user():
    return models.User().load()


def raw():
    return q("select 2")
