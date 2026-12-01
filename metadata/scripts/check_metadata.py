#!/usr/bin/env python3
"""Check the generated release end to end. Exits non-zero on any failure.

1. Pins: lairs 0.10.5 vendoring Layers lexicons 0.11.0; @atproto/lexicon 0.7.19.
2. lairs validation: every pub.layers.* record decodes into its generated lairs
   model (unknown fields and wrong types are rejected).
3. Strict lexicon validation: scripts/validate_lexicons.mjs over the Layers
   0.11.0 tree vendored in lairs and the chive lexicons (formats, lengths,
   required fields, ranges, blob shape, record-key syntax).
4. References: every at:// string in every record resolves. Internal
   references must name a generated record. References into PropBank and
   VerbNet must be in the pinned index (cache/lexical_refs.json), and with
   --live each one is fetched from the Layers PDS with lairs and its CID
   compared with the pinned CID.
5. Fidelity: the records reproduce every row of the trial-level CSVs (each
   judgment maps back to its participant, stimulus, and response), and every
   count matches data/.
6. Materials: the Exp 1a frames and lists match the deployed lists
   (materials/src/cloze-items.json, with the inventory's list and position
   columns), the Exp 1b items, questions, and options match the deployed
   prompts (materials/src/proportion-items.json), the Exp 2 lists match
   materials/src/similarity-items.json, every filling's renderedText is its
   expression's text, every parentRef/anchor locates the child in its parent,
   and every graph edge resolves.
7. Determinism: regenerating produces byte-identical files.

With --deployed-study <study.jzip> (repeatable), step 6 also reads the item
lists embedded in each deployed JATOS study archive (as data; nothing in it is
run) and checks that the materials/src/*-items.json file each one embeds
(cloze, proportion, or similarity) is identical to it.

Usage (from metadata/):
    .venv/bin/python scripts/check_metadata.py [--live] [--skip-determinism]
        [--deployed-study <study.jzip> ...]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from collections import Counter, defaultdict
from pathlib import Path

import accounts
import lairs
from lairs.records._generated import (
    acquisition, annotation, catalog, corpus, eprint, expression, graph,
    judgment, ontology, persona, resource,
)

META = Path(__file__).resolve().parent.parent
REPO = META.parent
DATA = REPO / "data"
LAIRS_LEX = Path(lairs.__file__).parent / "lexicons"
CHIVE_LEX = Path(os.environ.get("CHIVE_LEXICONS", Path.home() / "chive" / "lexicons"))
CONFIG = accounts.CONFIG
SUBMISSION = CONFIG["submission"]

MODELS = {
    "pub.layers.ontology.ontology": ontology.Ontology,
    "pub.layers.ontology.typeDef": ontology.TypeDef,
    "pub.layers.corpus.corpus": corpus.Corpus,
    "pub.layers.corpus.membership": corpus.Membership,
    "pub.layers.expression.expression": expression.Expression,
    "pub.layers.annotation.annotationLayer": annotation.AnnotationLayer,
    "pub.layers.graph.graphEdgeSet": graph.GraphEdgeSet,
    "pub.layers.resource.templateComposition": resource.TemplateComposition,
    "pub.layers.resource.collection": resource.Collection,
    "pub.layers.resource.entry": resource.Entry,
    "pub.layers.resource.collectionMembership": resource.CollectionMembership,
    "pub.layers.resource.template": resource.Template,
    "pub.layers.resource.filling": resource.Filling,
    "pub.layers.judgment.experimentDef": judgment.ExperimentDef,
    "pub.layers.judgment.judgmentSet": judgment.JudgmentSet,
    "pub.layers.judgment.agreementReport": judgment.AgreementReport,
    "pub.layers.acquisition.participant": acquisition.Participant,
    "pub.layers.persona.persona": persona.Persona,
    "pub.layers.eprint.eprint": eprint.Eprint,
    "pub.layers.eprint.dataLink": eprint.DataLink,
    "pub.layers.catalog.collection": catalog.Collection,
    "pub.layers.catalog.membership": catalog.Membership,
}

FAIL: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  ok    " if cond else "  FAIL  ") + msg)
    if not cond:
        FAIL.append(msg)


def load_records() -> list[dict]:
    out = []
    for sub in ("layers", "chive"):
        for p in sorted((META / sub).glob("*.jsonl")):
            for line in p.read_text().splitlines():
                out.append(json.loads(line))
    return out


def at_uris(v, out: list[str]) -> list[str]:
    if isinstance(v, dict):
        for x in v.values():
            at_uris(x, out)
    elif isinstance(v, list):
        for x in v:
            at_uris(x, out)
    elif isinstance(v, str) and v.startswith("at://"):
        out.append(v)
    return out


def read_csv(name: str) -> list[dict]:
    with (DATA / name).open(newline="") as f:
        return list(csv.DictReader(f))


def fm(v: dict) -> dict:
    """A record's or object's features (or properties) as a dict."""
    return {f["key"]: f["value"] for f in v.get("features", {}).get("entries", [])}


def html_text(html: str) -> str:
    """Plain text of a deployed Exp 1b prompt: <br/> -> newline, tags dropped."""
    return re.sub(r"<[^>]+>", "", html.replace("<br/>", "\n"))


PROP_ITEMS = json.loads((REPO / "materials/src/proportion-items.json").read_text())


def deployed_item_lists(jzip: Path) -> dict[str, object]:
    """The item lists embedded in a deployed JATOS study's bundle, parsed as data.

    jspsych-builder inlines each imported JSON file as JSON.parse('<literal>');
    this reads the single-quoted JS string literal and decodes it, and runs
    nothing from the archive."""
    import zipfile
    markers = {"cloze-items.json": "JSON.parse('{\"contentful_episodic\"",
               "proportion-items.json": "JSON.parse('{\"contentful\"",
               "similarity-items.json": "JSON.parse('[[{\"verb_type\""}
    out = {}
    with zipfile.ZipFile(jzip) as z:
        for name in z.namelist():
            if not name.endswith("/js/app.js"):
                continue
            src = z.read(name).decode("utf-8")
            for fn, marker in markers.items():
                i = src.find(marker)
                if i < 0:
                    continue
                j, buf = i + len("JSON.parse('"), []
                while src[j] != "'":
                    if src[j] == "\\":
                        n = src[j + 1]
                        if n == "x":
                            buf.append(chr(int(src[j + 2:j + 4], 16))); j += 4; continue
                        if n == "u":
                            buf.append(chr(int(src[j + 2:j + 6], 16))); j += 6; continue
                        buf.append({"n": "\n", "t": "\t", "r": "\r"}.get(n, n)); j += 2
                        continue
                    buf.append(src[j]); j += 1
                out[fn] = json.loads("".join(buf))
    return out


def tree_hash() -> str:
    h = hashlib.sha256()
    for sub in ("layers", "chive"):
        for p in sorted((META / sub).glob("*.jsonl")):
            h.update(p.name.encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true",
                    help="re-fetch every PropBank/VerbNet target from the Layers PDS")
    ap.add_argument("--skip-determinism", action="store_true")
    ap.add_argument("--deployed-study", action="append", default=[], type=Path,
                    help="a deployed JATOS study archive (.jzip) to compare the item lists with")
    args = ap.parse_args()

    print("1. pins")
    manifest = tomllib.loads((LAIRS_LEX / "MANIFEST.toml").read_text())["provenance"]
    from importlib.metadata import version
    check(version("lairs") == "0.10.5", f"lairs {version('lairs')} (pinned 0.10.5)")
    check(manifest["layers_version"] == "0.11.0",
          f"lairs vendors Layers lexicons {manifest['layers_version']} "
          f"(git {manifest['layers_git_sha'][:7]}, tree {manifest['lexicon_tree_hash'][:12]})")
    check(version("libipld").startswith("3."), f"libipld {version('libipld')} (3.x required)")
    pkg = json.loads((META / "node_modules/@atproto/lexicon/package.json").read_text())
    check(pkg["version"] == "0.7.19", f"@atproto/lexicon {pkg['version']} (pinned 0.7.19)")

    records = load_records()
    by_uri = {r["uri"]: r["value"] for r in records}
    check(len(by_uri) == len(records), f"{len(records)} records, all AT-URIs unique")
    def owner(r: dict) -> str:
        coll = r["value"]["$type"]
        return (SUBMISSION.split("/")[2] if coll.startswith("pub.chive.") else accounts.did(coll))
    check(all(r["uri"].startswith(f"at://{owner(r)}/{r['value']['$type']}/") for r in records)
          and len(set(accounts.ACCOUNTS.values())) == len(accounts.ACCOUNTS),
          f"every Layers record is in its namespace's account ({len(accounts.ACCOUNTS)} under "
          f"{accounts.ROOT_HANDLE}) and every chive citation in the submission's")

    print("2. lairs model validation")
    bad = []
    for r in records:
        v = r["value"]
        model = MODELS.get(v["$type"])
        if model is None:
            continue
        try:
            model.model_validate_json(json.dumps({k: x for k, x in v.items() if k != "$type"}))
        except Exception as exc:  # noqa: BLE001
            bad.append(f"{r['uri']}: {exc}")
    n_layers = sum(1 for r in records if r["value"]["$type"].startswith("pub.layers."))
    check(not bad, f"{n_layers - len(bad)}/{n_layers} pub.layers records decode into lairs models")
    for b in bad[:10]:
        print("        " + b)

    print("3. strict lexicon validation (@atproto/lexicon)")
    proc = subprocess.run(
        ["node", str(META / "scripts/validate_lexicons.mjs"), "--layers", str(LAIRS_LEX),
         "--chive", str(CHIVE_LEX), "--json"], capture_output=True, text=True)
    try:
        res = json.loads(proc.stdout)
    except json.JSONDecodeError:
        res = {"total": 0, "ok": 0, "failed": -1, "errors": [proc.stderr[-2000:]]}
    chive_rev = subprocess.run(["git", "-C", str(CHIVE_LEX), "rev-parse", "--short", "HEAD"],
                               capture_output=True, text=True).stdout.strip() or "?"
    check(res["failed"] == 0 and res["total"] == len(records),
          f"{res['ok']}/{res['total']} records valid against Layers 0.11.0 "
          f"({res.get('lexiconsLoaded', {}).get('layers')} docs) + chive "
          f"({res.get('lexiconsLoaded', {}).get('chive')} docs, git {chive_rev})")
    for e in res.get("errors", [])[:10]:
        print("        " + e)

    print("4. references")
    lex = json.loads((META / "cache/lexical_refs.json").read_text())
    pinned = {}
    for rs in lex["rolesets"].values():
        pinned[rs["uri"]] = rs["cid"]
        for c in rs.get("verbnetClasses", []):
            pinned[c["uri"]] = c["cid"]
    for v in lex["verbs"].values():
        pinned[v["propbankLemmaEntry"]["uri"]] = v["propbankLemmaEntry"]["cid"]
        for m in v["verbnetMembers"]:
            pinned[m["uri"]] = m["cid"]
            if m["classUri"]:
                pinned[m["classUri"]] = m["classCid"]
    levels = json.loads((META / "cache/measurement_levels.json").read_text())
    pinned[levels["ontology"]["uri"]] = levels["ontology"]["cid"]
    for lv in levels["levels"].values():
        pinned[lv["uri"]] = lv["cid"]
    acct = {a["did"]: name for name, a in lex["accounts"].items()}
    acct[levels["did"]] = "ontology.level.measurement"
    known_accounts = set(lex["accounts"]) | {"ontology.level.measurement"}
    own = set(accounts.ACCOUNTS.values())
    internal = external = submission_refs = 0
    dangling, unpinned = [], []
    ext_targets: Counter = Counter()
    ext_unique: dict[str, set] = defaultdict(set)
    for r in records:
        for u in at_uris(r["value"], []):
            authority = u.split("/")[2]
            if u == SUBMISSION:
                submission_refs += 1
            elif authority in own:
                internal += 1
                if u not in by_uri:
                    dangling.append(f"{r['uri']} -> {u}")
            else:
                external += 1
                ext_targets[acct.get(authority, authority)] += 1
                ext_unique[acct.get(authority, authority)].add(u)
                if u not in pinned and u not in (lex["propbankOntology"], lex["verbnetOntology"]):
                    unpinned.append(f"{r['uri']} -> {u}")
    check(not dangling, f"{internal} references within the release, all resolve to generated records")
    for d in dangling[:10]:
        print("        " + d)
    n_paper = sum(r["value"]["$type"] in ("pub.layers.eprint.eprint", "pub.layers.eprint.dataLink")
                  for r in records)
    check(all(r["value"]["eprintDid"] == SUBMISSION.split("/")[2] and r["value"]["eprintUri"] == SUBMISSION
              for r in records if r["value"]["$type"] == "pub.layers.eprint.dataLink"),
          f"{submission_refs} references to the chive submission, from the {n_paper} paper and "
          "data-link records and the citations")
    check(not unpinned and set(ext_targets) <= known_accounts,
          f"{external} references into PropBank/VerbNet/measurement levels "
          f"({len(set().union(*ext_unique.values()))} distinct records), all in the pinned index")
    for name, n in sorted(ext_targets.items()):
        print(f"        {name}: {n} references to {len(ext_unique[name])} records")
    if args.live:
        import httpx
        from lairs.atproto.pds import PdsClient
        from lairs.atproto.identity import resolve_pds
        _, _, sub_did, sub_coll, sub_rkey = SUBMISSION.split("/")
        sub = httpx.get(f"{resolve_pds(sub_did)}/xrpc/com.atproto.repo.getRecord",
                        params={"repo": sub_did, "collection": sub_coll, "rkey": sub_rkey}, timeout=60)
        check(sub.status_code == 200 and sub.json()["value"].get("title")
              == "Aspect is not a fixed property of linguistic expressions",
              "live: the chive submission exists and is this paper")
        targets = sorted(set().union(*ext_unique.values()))
        missing, moved = [], []
        with PdsClient("https://repo.layers.pub", client=httpx.Client(timeout=60)) as client:
            for u in targets:
                _, _, did, coll, rk = u.split("/")
                try:
                    env = client.get_record(did, coll, rk)
                except Exception as exc:  # noqa: BLE001
                    missing.append(f"{u}: {exc}")
                    continue
                if u in pinned and env.cid != pinned[u]:
                    moved.append(u)
        check(not missing, f"live: {len(targets) - len(missing)}/{len(targets)} PropBank/VerbNet/"
                           "measurement-level targets fetched from repo.layers.pub with lairs")
        for m in missing[:10]:
            print("        " + m)
        check(not moved, f"live: {len(targets) - len(moved)}/{len(targets)} targets unchanged "
                         "since pinning (CID match)")

    print("5. fidelity to data/")
    types = Counter(r["value"]["$type"] for r in records)
    cloze, prop, sim = read_csv("data-cloze.csv"), read_csv("data-proportion.csv"), read_csv("data-similarity.csv")
    inv, dist = read_csv("manner-result-sentences.csv"), read_csv("propbank-sense-distribution.csv")
    verbs = read_csv("manner-result-verbs.csv")
    exprs = {u: v for u, v in by_uri.items() if v["$type"] == "pub.layers.expression.expression"}
    feats_of = {u: fm(v) for u, v in exprs.items()}
    sentences = {v["text"]: u for u, v in exprs.items() if v["id"].split(":")[0] in
                 ("contentful", "bleached", "templatic")}
    texts = ({r["sentence_contentful_episodic"] for r in inv} | {r["sentence_bleached_episodic"] for r in inv}
             | {r["sentence_templatic_episodic"] for r in inv})
    check(set(sentences) == texts, f"{len(sentences)} sentence expressions == the "
                                   f"{len(texts)} distinct sentences in the inventory")
    generic = {v["text"]: u for u, v in exprs.items() if v["id"].split(":")[0] in
               ("contentful-generic", "bleached-generic")}
    gtexts = {r["sentence_contentful_generic"] for r in inv} | {r["sentence_bleached_generic"] for r in inv}
    check(set(generic) == gtexts and all(
        feats_of[u]["reported_in_paper"] == "false" and feats_of[u]["judgments_released"] == "false"
        for u in generic.values()),
          f"{len(generic)} generic sentence expressions == the {len(gtexts)} distinct generic "
          "sentences in the inventory, each marked not reported and without released judgments")
    fills = {u: v for u, v in by_uri.items() if v["$type"] == "pub.layers.resource.filling"}
    exp_name = {u: v["name"] for u, v in by_uri.items() if v["$type"] == "pub.layers.judgment.experimentDef"}
    layers = {u: v for u, v in by_uri.items() if v["$type"] == "pub.layers.annotation.annotationLayer"}

    def region_value(rr):
        layer = layers[rr["region"]["recordRef"]]
        ann = next(a for a in layer["annotations"] if a["uuid"] == rr["region"]["objectId"])
        return ann["label"], rr.get("categoricalValue", rr.get("scalarValue"))

    got = {"1a": Counter(), "1b": Counter(), "2": Counter()}
    for u, v in by_uri.items():
        if v["$type"] != "pub.layers.judgment.judgmentSet":
            continue
        ek = exp_name[v["experimentRef"]].split(":")[0].split()[-1]
        pid = v["agent"]["id"]
        for j in v["judgments"]:
            e = exprs[j["item"]["recordRef"]]
            ef = feats_of[j["item"]["recordRef"]]
            feats = fm(j)
            if ek == "1a":
                slots = dict(region_value(rr) for rr in j["regionResponses"])
                base = exprs[ef["sentence"]]["text"]
                assert fills[j["fillingRef"]]["expressionRef"] == j["item"]["recordRef"]
                got[ek][(pid, base, slots["preposition"], str(slots["numeral"]),
                         slots["time_unit"])] += 1
                assert j["categoricalValue"] == slots["preposition"]
            elif ek == "1b":
                base = exprs[ef["sentence"]]["text"]
                got[ek][(pid, base, ef["preposition"], ef["numeral"], ef["time_unit"],
                         str(j["scalarValue"]), str(j["responseTimeMs"]))] += 1
            else:
                s1, s2 = e["text"].split("\n")
                cv = j["continuousValue"]
                got[ek][(pid, s1, s2, str(cv["coefficient"] * 10 ** cv["exponent"]),
                         str(j["responseTimeMs"]), feats["sentences_reversed"])] += 1
    want = {
        "1a": Counter((r["participant"], r["sentence"], r["preposition"], r["numeral"], r["duration"])
                      for r in cloze),
        "1b": Counter((r["participant"], r["sentence"], r["preposition"], r["numeral"], r["duration"],
                       r["response"], r["rt"]) for r in prop),
        "2": Counter((r["participant"], r["sentence1"], r["sentence2"], r["response"], r["rt"],
                      r["sentences_reversed"].lower()) for r in sim),
    }
    for ek, fn in (("1a", "data-cloze.csv"), ("1b", "data-proportion.csv"), ("2", "data-similarity.csv")):
        check(got[ek] == want[ek], f"{sum(got[ek].values())} judgments reproduce all "
                                   f"{sum(want[ek].values())} rows of {fn} (participant, stimulus, response, rt)")
    # every remaining column of the trial files, rebuilt from the records
    args_of = {}
    for v in layers.values():
        if v.get("subkind") == "argument-head":
            a = {x["label"]: x for x in v["annotations"]}
            af = {k: fm(a[k]) for k in a}
            args_of[v["expression"]] = (a["subject"]["value"], a["object"]["value"],
                                        af["subject"].get("plural", "false"), af["object"].get("plural", "false"),
                                        af["subject"].get("mass", "false"), af["object"].get("mass", "false"))

    def row_attrs(text: str) -> tuple:
        u = sentences[text]
        f = feats_of[u]
        gen = f["generality"]
        return (f["verb"], f["verb_type"], gen, f.get("propbank_sense", gen),
                f.get("concreteness", gen), f["clause_type"], *args_of[u])

    cols = ("verb", "verb_type", "contentfulness", "propbank_sense", "concreteness", "clause_type",
            "subject_noun", "object_noun", "subject_noun_plural", "object_noun_plural",
            "subject_noun_mass", "object_noun_mass")
    for fn, rows in (("data-cloze.csv", cloze), ("data-proportion.csv", prop)):
        bad_rows = [r for r in rows if row_attrs(r["sentence"]) != tuple(
            r[c].lower() if c.endswith(("_plural", "_mass")) else r[c] for c in cols)
            or r["condition"] != f"{r['contentfulness']}_{r['clause_type']}"]
        check(not bad_rows, f"{fn}: verb, verb_type, contentfulness, propbank_sense, concreteness, "
                            f"clause_type, condition, and the six noun columns follow from the "
                            f"sentence records for all {len(rows)} rows")
    pair_senses = {}
    for v in layers.values():
        if v.get("subkind") == "sense" and exprs[v["expression"]].get("kind") == "sentence-pair":
            a = {fm(x)["position"]: x for x in v["annotations"]}
            pair_senses[v["expression"]] = {
                **{f"propbank_sense{i}": fm(a[f"sentence{i}"])["sense_label_in_data"] for i in (1, 2)},
                **{f"concreteness{i}": fm(a[f"sentence{i}"])["concreteness"] for i in (1, 2)}}
    pair_feats = {}
    for u, v in exprs.items():
        if v.get("kind") == "sentence-pair":
            f = feats_of[u]
            pair_feats[tuple(v["text"].split("\n"))] = {
                "verb": f["verb"],
                **{c: f.get(f"csv.{c}") for c in ("verb_type", "contentfulness1", "contentfulness2",
                                                  "propbank_sense1", "propbank_sense2",
                                                  "concreteness1", "concreteness2")},
                **pair_senses.get(u, {})}
    pcols = ("verb", "verb_type", "contentfulness1", "contentfulness2", "propbank_sense1",
             "propbank_sense2", "concreteness1", "concreteness2")
    bad_rows = [r for r in sim if tuple(pair_feats[(r["sentence1"], r["sentence2"])][c]
                                        for c in pcols) != tuple(r[c] for c in pcols)]
    check(not bad_rows, f"data-similarity.csv: verb, verb_type, contentfulness1/2, propbank_sense1/2, "
                        f"concreteness1/2 follow from the pair records and their sense layers "
                        f"for all {len(sim)} rows")
    sim_test = [r for r in sim if r["verb_type"] != "calibration"]
    bad_rows = [r for r in sim_test if (r["contentfulness1"], r["contentfulness2"]) != (
        feats_of[sentences[r["sentence1"]]]["generality"],
        feats_of[sentences[r["sentence2"]]]["generality"])]
    check(not bad_rows, f"data-similarity.csv: contentfulness1/2 match the generality of "
                        f"sentence1/2 for all {len(sim_test)} test rows")
    lists = Counter()
    for v in by_uri.values():
        if v["$type"] == "pub.layers.judgment.judgmentSet":
            lists[(v["agent"]["id"], exp_name[v["experimentRef"]].split(":")[0].split()[-1],
                   fm(v)["list_num"])] += 1
    want_lists = Counter({(r["participant"], ek, r["list_num"]): 1 for ek, rows in
                          (("1a", cloze), ("1b", prop), ("2", sim)) for r in rows})
    check(set(lists) == set(want_lists), f"list_num of all {len(lists)} judgment sets matches the data")
    jsets = Counter(exp_name[v["experimentRef"]].split(":")[0].split()[-1]
                    for v in by_uri.values() if v["$type"] == "pub.layers.judgment.judgmentSet")
    pp = {k: len({r["participant"] for r in rows}) for k, rows in (("1a", cloze), ("1b", prop), ("2", sim))}
    check(dict(jsets) == pp, f"judgment sets per experiment {dict(jsets)} == participants per file {pp}")
    allpp = {r["participant"] for rows in (cloze, prop, sim) for r in rows}
    check(types["pub.layers.acquisition.participant"] == len(allpp),
          f"{types['pub.layers.acquisition.participant']} participant records == {len(allpp)} distinct UUIDs")
    # who produced each judgment set: one produced-by edge per set, to its participant
    part_id = {u: v["participantId"] for u, v in by_uri.items()
               if v["$type"] == "pub.layers.acquisition.participant"}
    produced_by = {}
    for v in by_uri.values():
        if v["$type"] == "pub.layers.graph.graphEdgeSet" and v.get("edgeType") == "produced-by":
            for e in v["edges"]:
                produced_by[e["source"]["recordRef"]] = e["target"]["recordRef"]
    js_all = {u: v for u, v in by_uri.items() if v["$type"] == "pub.layers.judgment.judgmentSet"}
    check(set(produced_by) == set(js_all) and all(
        part_id[produced_by[u]] == v["agent"]["id"] for u, v in js_all.items()),
          f"{len(produced_by)} produced-by edges link every judgment set to the participant "
          "whose participantId is its agent.id")
    deployed_1b = sum(len(lst) for g in PROP_ITEMS.values() for lst in g)
    n_expr = (len(texts) + len(gtexts) + len(texts) + 3 * deployed_1b
              + len({(r["sentence1"], r["sentence2"]) for r in sim}))
    check(n_expr == types["pub.layers.expression.expression"],
          f"{types['pub.layers.expression.expression']} expressions == sentences + generic sentences "
          f"+ Exp 1a frames + 3 x {deployed_1b} deployed Exp 1b items (item, stimulus, question) "
          "+ Exp 2 pairs")
    dist_entries = [v for v in by_uri.values() if v["$type"] == "pub.layers.resource.entry"
                    and any(k.get("label", "").startswith(("OntoNotes", "PropBank")) for k in v.get("knowledgeRefs", []))
                    and any(f["key"] == "count" for f in v.get("features", {}).get("entries", []))]
    check(len(dist_entries) == len(dist), f"{len(dist_entries)} distribution entries == {len(dist)} rows "
                                         "of propbank-sense-distribution.csv")
    got_dist = {(v["lemma"], v["form"]): fm(v) for v in dist_entries}
    check(all(got_dist[(r["verb"], r["sense"])]["count"] == r["count"]
              and got_dist[(r["verb"], r["sense"])]["logp_sense_given_verb"] == r["logp_sense_given_verb"]
              for r in dist), "distribution counts and log-probabilities match the CSV verbatim")
    verb_entries = {v["lemma"] for v in by_uri.values() if v["$type"] == "pub.layers.resource.entry"
                    and v.get("form") == v.get("lemma") and v.get("features")
                    and any(f["key"] == "verb_past" for f in v["features"]["entries"])}
    check(verb_entries == {r["verb"] for r in verbs}, f"{len(verb_entries)} verb entries == "
                                                      "manner-result-verbs.csv")
    sense_layers = [v for v in layers.values() if v.get("subkind") == "sense"
                    and v.get("sourceMethod") == "manual-native"
                    and exprs[v["expression"]].get("kind") == "sentence"]
    contentful_ok = all(
        len(v["annotations"]) == 1 for v in sense_layers
        if exprs[v["expression"]]["id"].startswith("contentful:"))
    check(len(sense_layers) == len(texts) and contentful_ok,
          f"{len(sense_layers)} sense layers; each contentful sentence carries exactly one roleset")
    subsense = {u: v for u, v in by_uri.items() if v["$type"] == "pub.layers.ontology.typeDef"
                and v.get("parentTypeRef")}
    sense_types = {a["ontologyTypeRef"] for v in layers.values() if v.get("subkind") == "sense"
                   for a in v["annotations"]}
    want_ss = {(r["propbank_sense"].split(":")[0], r["concreteness"]) for r in inv}
    check({(fm(v)["roleset"], fm(v)["concreteness"]) for v in subsense.values()} == want_ss
          and sense_types <= set(subsense),
          f"{len(subsense)} sub-sense typeDefs (parentTypeRef = PropBank roleset) == the "
          f"{len(want_ss)} (roleset, concreteness) pairs of the inventory; every sense and "
          "sense-weight annotation is typed by one")
    mismatch = sorted(r["verb"] for r in verbs
                      if r["verb_type"] != next(x["verb_type"] for x in inv if x["verb"] == r["verb"]))
    print(f"  note  verb_type disagreements between manner-result-verbs.csv and the other files: "
          f"{mismatch or 'none'} (carried on the entry as verb_type_in_manner_result_verbs_csv)")

    print("6. materials and structure")
    cats = {u: v for u, v in by_uri.items() if v["$type"] == "pub.layers.catalog.collection"}
    members = defaultdict(list)
    for v in by_uri.values():
        if v["$type"] == "pub.layers.catalog.membership" and v["role"] == "stimulus-for":
            members[v["catalogRef"]].append((v.get("ordinal"), v["member"]["ref"]["recordRef"]))
    list_nodes = {(fm(v)["experiment"], fm(v)["list_num"]): u for u, v in cats.items()
                  if v["kind"] == "stimulus-set"}
    # Exp 1a: frames == the deployed lists, in deployed order, and the inventory columns
    cloze_items = json.loads((REPO / "materials/src/cloze-items.json").read_text())
    bad = []
    for cond, gen in (("contentful_episodic", "contentful"), ("bleached_episodic", "bleached"),
                      ("templatic_episodic", "templatic")):
        for li, lst in enumerate(cloze_items[cond]):
            node = list_nodes.get((f"1a/{gen}", str(li)))
            got_l = [exprs[m]["text"] for _, m in sorted(members.get(node, []))]
            if got_l != lst:
                bad.append((cond, li))
    frames = {v["text"] for u, v in exprs.items() if v["id"].startswith("exp1a:")}
    deployed_frames = {f for c in ("contentful_episodic", "bleached_episodic", "templatic_episodic")
                       for lst in cloze_items[c] for f in lst}
    pos_bad = [r for r in inv for c in ("contentful_episodic", "bleached_episodic", "templatic_episodic")
               if cloze_items[c][int(r[f"cloze_list_{c}"])][int(r[f"cloze_position_{c}"])]
               != r[f"sentence_{c}"].rstrip(".") + " %_% %_% %_%."]
    check(not bad and frames == deployed_frames and not pos_bad,
          f"{len(frames)} Exp 1a frame expressions == the deployed frames; the 7 Exp 1a list nodes "
          "list them in deployed order, which the inventory's cloze_list/cloze_position columns "
          "reproduce")
    gen_bad = [u for u in generic.values() if cloze_items[feats_of[u]["cloze_condition"]][
        int(feats_of[u]["cloze_list"])][int(feats_of[u]["cloze_position"])] != feats_of[u]["cloze_frame"]
        or not feats_of[u]["cloze_frame"].startswith(exprs[u]["text"].rstrip("."))]
    check(not gen_bad, f"the {len(generic)} generic sentences carry their deployed (unreported) "
                       "Exp 1a list, position, and frame")
    # Exp 1b: item, stimulus, and question text == the deployed prompts; options too
    prop_items = PROP_ITEMS
    by_id = {v["id"]: u for u, v in exprs.items() if v.get("kind") == "item"}
    q_fill = {f["expressionRef"]: f for f in fills.values() if f.get("expressionRef")}
    bad_items, bad_q, bad_opt, bad_list = [], [], [], []
    for gen, lsts in prop_items.items():
        for li, lst in enumerate(lsts):
            node = list_nodes.get((f"1b/{gen}", str(li)))
            if {m for _, m in members.get(node, [])} != {by_id.get(it["item_id"]) for it in lst}:
                bad_list.append((gen, li))
            for it in lst:
                u = by_id.get(it["item_id"])
                shown = html_text(it["prompt"])
                if u is None or exprs[u]["text"] != shown:
                    bad_items.append(it["item_id"])
                    continue
                q = feats_of[u]["question"]
                question = shown.split("\n\n")[1]
                if exprs[q]["text"] != question or "likely" not in question:
                    bad_q.append(it["item_id"])
                if [fm(q_fill[q])[f"option.{i}"] for i in range(5)] != it["options"]:
                    bad_opt.append(it["item_id"])
    n_items = sum(len(lst) for g in prop_items.values() for lst in g)
    check(not bad_items, f"{len(by_id)} Exp 1b item expressions == the {n_items} deployed items; each "
                         "item's text is its deployed prompt (sentence, blank line, question)")
    check(not bad_q and not bad_opt,
          f"every Exp 1b question expression is the deployed question verbatim ('likely'; 'that "
          f"second' when N = 1), and its filling carries the item's five deployed options")
    check(not bad_list, "the 15 Exp 1b list nodes list exactly the deployed items "
                        "(contentful list 1 included, with no judgment sets)")
    unseen = [(g, li) for g, lsts in prop_items.items() for li, _ in enumerate(lsts)
              if not any(v["role"] == "produce" for v in by_uri.values()
                         if v["$type"] == "pub.layers.catalog.membership"
                         and v["catalogRef"] == list_nodes[(f"1b/{g}", str(li))])]
    check(unseen == [("contentful", 1)], f"Exp 1b lists without released judgments: {unseen}")
    for jzip in args.deployed_study:
        found = deployed_item_lists(jzip)
        for name, data in found.items():
            mine = json.loads((REPO / "materials/src" / name).read_text())
            check(data == mine, f"materials/src/{name} is identical to the item list deployed "
                                f"in {jzip.name}")
        if not found:
            check(False, f"{jzip.name}: no cloze or proportion item list found")
    # Exp 2: lists == the deployed lists plus the 8 calibration pairs
    sim_items = json.loads((REPO / "materials/src/similarity-items.json").read_text())
    pairs = {tuple(v["text"].split("\n")): u for u, v in exprs.items() if v.get("kind") == "sentence-pair"}
    cal = {u for u, v in exprs.items() if feats_of[u].get("purpose") == "calibration"}
    bad2 = [li for li, lst in enumerate(sim_items)
            if {m for _, m in members[list_nodes[("2", str(li))]]}
            != cal | {pairs[(x["sentence1"], x["sentence2"])] for x in lst}]
    check(not bad2, f"the {len(sim_items)} Exp 2 list nodes list the deployed pairs plus the "
                    f"{len(cal)} calibration pairs")
    # materialization: every filling's renderedText is its expression's text
    bad_fill = [u for u, f in fills.items() if f.get("expressionRef")
                and exprs[f["expressionRef"]]["text"] != f["renderedText"]]
    check(not bad_fill, f"{len(fills)} fillings: each renderedText equals the text of the "
                        "expression it materializes")
    # nesting: parentRef points at the container and the anchor locates the child in it
    bad_nest = []
    n_nested = 0
    for u, v in exprs.items():
        if v.get("parentRef"):
            n_nested += 1
            sp = v["anchor"]["textSpan"]
            parent = exprs[v["parentRef"]]["text"]
            if parent[sp["charStart"]:sp["charEnd"]] != v["text"]:
                bad_nest.append(u)
    check(not bad_nest, f"{n_nested} nested expressions: each anchor locates the child's text in "
                        "its parent's")
    # graph edges: every endpoint resolves (in the release, or in the pinned index)
    n_edges, bad_edges = 0, []
    for u, v in by_uri.items():
        if v["$type"] == "pub.layers.graph.graphEdgeSet":
            for e in v["edges"]:
                n_edges += 1
                for end in (e["source"]["recordRef"], e["target"]["recordRef"]):
                    if end not in by_uri and end not in pinned:
                        bad_edges.append((u, end))
    check(not bad_edges, f"{n_edges} edges in {types['pub.layers.graph.graphEdgeSet']} edge sets; "
                         "every source and target resolves")
    # model fits: annotationRefs name the layers each fit produced, whose dependencies name it
    fit_ok = True
    for u, v in by_uri.items():
        if v["$type"] == "pub.layers.eprint.dataLink" and v["dataKind"] == "model-output":
            for a in v.get("annotationRefs", []):
                deps = {d["recordRef"] for d in layers[a]["metadata"]["dependencies"]}
                fit_ok &= u in deps and set(v["experimentRefs"]) <= deps
    check(fit_ok, "each model-fit dataLink's annotationRefs are layers whose dependencies name "
                  "that fit and the experiment definitions it consumed")

    if not args.skip_determinism:
        print("7. determinism")
        before = tree_hash()
        subprocess.run([sys.executable, str(META / "scripts/generate_metadata.py")],
                       check=True, capture_output=True)
        after = tree_hash()
        check(before == after, f"regeneration is byte-identical (tree sha256 {after[:16]})")

    print()
    if FAIL:
        print(f"{len(FAIL)} check(s) FAILED")
        sys.exit(1)
    print("all checks passed")


if __name__ == "__main__":
    main()
