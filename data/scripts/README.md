# Data scripts

This directory contains the scripts that build the trial-level CSVs in `data/`
from the raw JATOS output, and the script that builds
`data/propbank-sense-distribution.csv` from OntoNotes. The Layers metadata
records for the dataset are built in [`metadata/`](../../metadata/), as
described under Layers metadata records below.

## Building the trial-level CSVs from raw JATOS output

Each script builds one CSV in `data/` from the raw JATOS result files.

| script | writes | reads |
|---|---|---|
| `make_cloze_data.py` | `data/data-cloze.csv` | raw JATOS + `manner-result-sentences.csv` + `materials/src/cloze-items.json` |
| `make_proportion_data.py` | `data/data-proportion.csv` | raw JATOS + `manner-result-sentences.csv` + `materials/src/proportion-items.json` |
| `make_similarity_data.py` | `data/data-similarity.csv` | raw JATOS + `manner-result-sentences.csv` + `materials/src/similarity-items.json` |
| `anonymize.py` | n/a | the participant map (see below) |

Each script reads its raw JATOS dumps, recovers the condition and list a
participant saw by matching against the deployed stimulus lists, joins the
responses to the sentence inventory, and pseudonymizes the participant IDs
before writing its CSV. Paths resolve from the repository root, so a script
can be run from any directory.

## Experiment 1a conditions

Experiment 1a ran five conditions, and `materials/src/cloze-items.json` holds the
deployed lists of all five. The paper reports the three episodic ones
(`contentful_episodic`, `bleached_episodic`, `templatic_episodic`), and
`make_cloze_data.py` writes only those. The tuple `REPORTED_CONDITIONS` at the
top of the script lists them. The script recovers every session's condition and
list from the lists of all five conditions and leaves out sessions in a
condition not in the tuple. The two generic conditions (`contentful_generic`,
`bleached_generic`) were run but are not reported or released here.

To add the generic data, add `"contentful_generic"` and `"bleached_generic"` to
`REPORTED_CONDITIONS` and rerun `make_cloze_data.py`. No other change is
needed. The inventory already has the generic sentences and their lists, and
the script strips the generic items' two blanks, leaves `numeral` empty (generic
trials did not ask for one), and checks that every generic sentence has 10
(contentful) or 20 (bleached) responses. The episodic rows of `data-cloze.csv`
stay the same. On a generic row, `clause_type` is `generic`, and the noun
columns, including `*_plural` and `*_mass`, are those of the episodic sentence
of the same inventory row. The generic sentence uses the same head nouns as
bare plurals or mass nouns.

Downstream of `data-cloze.csv`, the analyses (`analysis/reproduce.ipynb`) and
`materials/scripts/make_proportion_items.ipynb` keep only
`clause_type == "episodic"`, so generic rows leave their results unchanged.
The Layers metadata do not yet cover generic rows.
`metadata/scripts/generate_metadata.py` builds sentence records and Experiment
1a condition records from the three episodic conditions only (`SENTENCES`,
`CLOZE_COND`), and `check_metadata.py` compares the records against the
episodic sentences of the inventory. Both need generic sentences and conditions
added before they will run on a `data-cloze.csv` that includes generic rows.

## Raw dumps

The raw JATOS files carry participants' Prolific IDs and are not published. The
scripts can be used to format new data collected with the experiments in
`materials/`. Export the results from JATOS and point `RAW_JATOS_DIR` at the
directory that holds the export folders:

```bash
export RAW_JATOS_DIR=~/path/to/jatos-dumps    # holds jatos_results_data_*/
export PARTICIPANT_ID_MAP=~/private/participant-id-map.json
python data/scripts/make_proportion_data.py
```

Each script reads every export in the directory and uses the sessions of its
own experiment, so one directory can hold the exports of all three. Every trial
must have a `PROLIFIC_PID` field, which the experiments record from the URL.
Each script overwrites its CSV in `data/`. The Experiment 1b items are built from
`data-cloze.csv`, so regenerating them after replacing that file gives different
items.

## Participant anonymization

Every participant identifier in `data/` is a UUID with no relationship to the
underlying Prolific ID. Prolific IDs are stable across studies, so
publishing one lets anyone holding data from a different study link a
participant between the two. The scripts pass every `PROLIFIC_PID` through
`anonymize.ParticipantAnonymizer.pseudonym()`, so no raw ID is written to a
CSV.

Pseudonyms must be stable, so that a participant gets the same UUID on every
rerun and in all three experiments. We thus keep the mapping in a JSON file
whose location is set with `PARTICIPANT_ID_MAP`. This file can re-identify
participants, so `.gitignore` excludes it.

We use one map across all three experiments, so a participant who took part in
more than one study has the same UUID in each.

## Sample sizes

The scripts keep the number of participants per list that the paper reports (10
for contentful and similarity lists, 20 for bleached lists, and 40 for templatic
lists). In Experiments 1a and 1b, when a list has more sessions than this, the
first ones read are kept. When a list has fewer, `make_cloze_data.py` stops and
the other two scripts write a file ending in `-partial.csv`.

## The PropBank sense distribution

`make_propbank_sense_distribution.py` builds
`data/propbank-sense-distribution.csv`, the per-verb PropBank-roleset counts that
weight the multi-membership terms, from OntoNotes 5.0.

OntoNotes is LDC-licensed and not distributed here, so running the script
requires a local copy of the release tarball. The script reads the tarball
without extracting it. Point `ONTONOTES_ARCHIVE` at the `.tgz` and run:

```bash
export ONTONOTES_ARCHIVE=~/path/to/ontonotes-release-5.0_LDC2013T19.tgz
python3 data/scripts/make_propbank_sense_distribution.py
```

This writes `data/propbank-sense-distribution.csv`, which is identical to the
released file. `--verb open` also prints a single verb's distribution, and
`--out-dir` writes the CSV to another directory. `--help` lists the language,
part-of-speech, and output options.

---

# Layers metadata records

The Layers (and chive) records for this dataset are built and validated in
[`metadata/`](../../metadata/), with the `lairs` client and the current
`pub.layers.*` lexicons. See `metadata/README.md`.
