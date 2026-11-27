import sqlite3


def connect():
    return sqlite3.connect(":memory:")


def query(sql):
    conn = connect()
    return conn.execute(sql).fetchall()
