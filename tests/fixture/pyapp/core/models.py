from .db import query


class User:
    def load(self):
        return self.parse(query("select 1"))

    def parse(self, rows):
        return rows
