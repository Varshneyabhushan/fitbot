"""The data service's operations: the only ways to write the health database.

Each is one use case, run in one transaction and recorded in ingest_log. Their limits
come from the build's settings, which the agent cannot change. Flat peers: none imports
another; shared helpers live in ``shared``.
"""
