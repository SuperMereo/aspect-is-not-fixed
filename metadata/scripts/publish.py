#!/usr/bin/env python3
"""Plan, and on request apply, the publication of the Layers records.

Dry run by default: prints the create/update plan for each account and sends
nothing. With ``--yes`` it writes the records, as generated and validated, to the
accounts in ``release.toml`` through lairs' ``WriteClient.apply_writes``. The
records in ``chive/`` belong to the submission's account and are not written.

Usage (from metadata/):
    .venv/bin/python scripts/publish.py              # dry run: show the plan
    .venv/bin/python scripts/publish.py --yes --credentials <dir>

``<dir>`` holds one ``<handle>.json`` per account with its ``did`` and
``password``, as ``layers-repo provision`` writes them.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import accounts
import httpx
from lairs.atproto import auth
from lairs.atproto.identity import resolve_pds
from lairs.atproto.pds import PdsClient
from lairs.author.publish import (
    APPLY_WRITES_CHUNK, WriteClient, WriteOp, _record_cid, order_writes,
)

META = Path(__file__).resolve().parent.parent
MAX_REQUEST = 900_000   # bytes; the server refuses JSON bodies over 1 MB


def load() -> list[dict]:
    out = []
    for p in sorted((META / "layers").glob("*.jsonl")):
        out += [json.loads(line) for line in p.read_text().splitlines()]
    return out


def batches(ops: list[WriteOp]) -> list[list[WriteOp]]:
    """Split writes so that each request fits the server's limits."""
    out: list[list[WriteOp]] = []
    size = 0
    for op in ops:
        n = len(json.dumps(op.value).encode()) + 300
        if not out or size + n > MAX_REQUEST or len(out[-1]) == APPLY_WRITES_CHUNK:
            out.append([])
            size = 0
        out[-1].append(op)
        size += n
    return out


def credentials(directory: Path, name: str) -> str:
    path = directory / f"{accounts.handle(name)}.json"
    cred = json.loads(path.read_text())
    if cred["did"] != accounts.ACCOUNTS[name]:
        sys.exit(f"{path.name}: the DID differs from release.toml")
    return cred["password"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--yes", action="store_true", help="actually write the records")
    ap.add_argument("--credentials", type=Path, help="directory of <handle>.json files")
    args = ap.parse_args()
    if args.yes and args.credentials is None:
        ap.error("--yes needs --credentials")

    by_account: dict[str, list[dict]] = defaultdict(list)
    for r in load():
        by_account[accounts.account(r["value"]["$type"])].append(r)

    plans: dict[str, tuple[str, list[WriteOp]]] = {}
    for name, did in accounts.ACCOUNTS.items():
        records = by_account[name]
        endpoint = resolve_pds(did)
        print(f"{accounts.handle(name)} ({did} on {endpoint}): {len(records)} records")
        if any(r["uri"].split("/")[2] != did for r in records):
            sys.exit("  a record belongs to another account: regenerate (README, Publishing)")
        on_pds: dict[str, str] = {}
        with PdsClient(endpoint, client=httpx.Client(timeout=120)) as reader:
            for coll in sorted({r["value"]["$type"] for r in records}):
                try:
                    for env in reader.list_records(did, coll):
                        on_pds[env.uri] = env.cid
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code not in (400, 404):
                        raise
        ops, plan = [], Counter()
        for r in records:
            _, _, _, coll, rk = r["uri"].split("/")
            cid = _record_cid(r["value"])
            action = ("create" if r["uri"] not in on_pds
                      else "update" if on_pds[r["uri"]] != cid else None)
            if action:
                ops.append(WriteOp(action=action, collection=coll, rkey=rk, uri=r["uri"],
                                   cid=cid, value=r["value"]))
            plan[(coll, action or "unchanged")] += 1
        for (coll, action), n in sorted(plan.items()):
            print(f"  {action:9s} {n:6d}  {coll}")
        local = {r["uri"] for r in records}
        if stray := sorted(u for u in on_pds if u not in local):
            print(f"  {len(stray)} record(s) not in the release (left untouched)")
            for u in stray[:10]:
                print("    " + u)
        plans[name] = (endpoint, ops)
    if not args.yes:
        print("dry run: nothing written (pass --yes --credentials <dir> to publish)")
        return

    passwords = {name: credentials(args.credentials, name) for name in accounts.ACCOUNTS}
    n_failed = 0
    for name, (endpoint, ops) in plans.items():
        did = accounts.ACCOUNTS[name]
        session = auth.login(did, passwords[name], pds=endpoint)
        status: Counter = Counter()
        failed = []
        with WriteClient(endpoint, did, client=auth.authed_client(session)) as wc:
            for batch in batches(order_writes(ops)):
                results = wc.apply_writes(batch)
                status.update(res.status for res in results)
                failed += [res for res in results if res.status == "failed"]
        print(f"{accounts.handle(name)}: {dict(status)}", flush=True)
        for res in failed[:20]:
            print(f"  failed {res.uri}: {res.reason}")
        n_failed += len(failed)
    sys.exit(1 if n_failed else 0)


if __name__ == "__main__":
    main()
