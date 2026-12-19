"""Schema migration for native job files (P1a)."""

from __future__ import annotations

from .. import SCHEMA_VERSION


class NewerSchemaError(ValueError):
    pass


def migrate(d: dict) -> dict:
    env = d.get("envelope") or {}
    if env.get("product") not in (None, "conversational-lathe"):
        raise ValueError(f"file is a {env.get('product')} job, not a lathe job")
    ver = int(env.get("schema", 0))
    if ver > SCHEMA_VERSION:
        raise NewerSchemaError(f"file schema {ver} is newer than this application ({SCHEMA_VERSION})")
    if ver == 0:
        # pre-release drafts had no envelope; nothing else differs yet
        d.setdefault("envelope", {})["schema"] = SCHEMA_VERSION
    return d
