"""Search: the query language of the shot search, and the calls to the documentation server.

``shots`` reads a shot query. ``docs`` holds the documentation server's settings and
searches its passages with the service token, ``ask`` relays its public chat's answer,
and ``check`` asks at startup whether the documentation server knows the token and
lists image-roll among its public sources. ``docs/api.md`` §1.4 and §4.14 to §4.16
describe them, and ADR-0017 records why the server makes the calls.
"""
