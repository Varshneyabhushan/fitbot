"""Persistence: the SQLite database. Connecting, migrations, and the SQL each write needs.

Plain functions over a connection, no repository abstraction: the database is SQLite by
design, and tests run against a real SQLite file.
"""
