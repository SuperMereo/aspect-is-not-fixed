#!/usr/bin/env python3
"""Pin the measurement-level ontology the release's measures point at.

Every measured property in the release (the response of each experiment and
each derived measure) is linked by a ``measured-on`` graph edge to a scale type
in the measurement-level meta-ontology of the Layers repository, the same
targets MegaAttitude's ``graph.measures.eng`` edges use. This script resolves
that account with lairs, reads its ontology and typeDef records, and writes
``metadata/cache/measurement_levels.json`` (DID-based AT-URI and CID of each
record), which ``generate_metadata.py`` reads so generation needs no network.

    ontology.level.measurement.repo.layers.pub   1 ontology + 7 typeDefs

Usage (from metadata/):  .venv/bin/python scripts/resolve_measurement_levels.py
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from lairs.atproto.identity import resolve_handle, resolve_pds
from lairs.atproto.pds import PdsClient

META = Path(__file__).resolve().parent.parent
OUT = META / "cache" / "measurement_levels.json"
HANDLE = "ontology.level.measurement.repo.layers.pub"


def main() -> None:
    did = str(resolve_handle(HANDLE))
    pds = str(resolve_pds(did))
    out = {"handle": HANDLE, "did": did, "pds": pds, "ontology": None, "levels": {}}
    with PdsClient(pds, client=httpx.Client(timeout=120)) as client:
        for env in client.list_records(did, "pub.layers.ontology.ontology"):
            out["ontology"] = {"uri": env.uri, "cid": env.cid, "name": env.value.get("name")}
        for env in client.list_records(did, "pub.layers.ontology.typeDef"):
            name = env.value["name"]
            out["levels"][name] = {"uri": env.uri, "cid": env.cid,
                                   "gloss": env.value.get("gloss") or ""}
    out["levels"] = dict(sorted(out["levels"].items()))
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"{HANDLE} ({did}): {len(out['levels'])} levels -> {OUT.relative_to(META)}")


if __name__ == "__main__":
    main()
