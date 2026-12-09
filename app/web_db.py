from flask import current_app, g

from app.database import connect_database


def get_db():
    if "db" not in g:
        g.db = connect_database(
            current_app.config["DATABASE"]
        )

    return g.db


def close_db(error=None):
    connection = g.pop("db", None)

    if connection is not None:
        connection.close()
