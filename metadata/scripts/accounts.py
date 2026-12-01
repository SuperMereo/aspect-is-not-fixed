"""The accounts in release.toml and the record keys derived from their handles."""

from __future__ import annotations

import hashlib
import tomllib
from pathlib import Path

CONFIG = tomllib.loads((Path(__file__).resolve().parent.parent / "release.toml").read_text())
ACCOUNTS: dict[str, str] = CONFIG["accounts"]   # account name -> DID
ROOT_HANDLE = f"{CONFIG['stem']}.repo.{CONFIG['domain']}"


def account(collection: str) -> str:
    """The name of the account that holds a pub.layers collection."""
    namespace = collection.split(".")[2]
    return "root" if namespace == "catalog" else namespace


def handle(name: str) -> str:
    """The handle of an account in release.toml."""
    return ROOT_HANDLE if name == "root" else f"{name}.{ROOT_HANDLE}"


def did(collection: str) -> str:
    """The DID of the account that holds a pub.layers collection."""
    return ACCOUNTS[account(collection)]


def rkey(collection: str, local_id: str) -> str:
    """The first 24 hex digits of SHA-256 over <handle>|<collection>|<local_id>."""
    seed = f"{handle(account(collection))}|{collection}|{local_id}".encode()
    return hashlib.sha256(seed).hexdigest()[:24]
