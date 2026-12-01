#!/usr/bin/env python3
"""Build `data/data-proportion.csv` from the raw Experiment 1b (proportion) JATOS
output.

Experiment 1b showed each sentence with a temporal modifier already filled in
and asked what proportion of that span the event occupied. Every trial is a
`survey-likert` record whose response key is the item ID built by
`materials/scripts/make_proportion_items.ipynb`. That ID encodes the design
(contentfulness, verb, sentence, preposition, numeral, and time unit), so the
trial's condition is recovered by splitting the string.

The participant's list is inferred as in the cloze script. The first Likert
trial's item ID is looked up across the deployed lists in
`materials/src/proportion-items.json`, and the list that contains it gives the
condition for the rest of the file.

If any list is under quota, the script prints the JATOS batch-session JSON
needed to recruit the remaining participants and writes
`data/data-proportion-partial.csv` instead of `data/data-proportion.csv`. This
was used during data collection. With the full sample, the script writes
`data/data-proportion.csv`.

Raw `PROLIFIC_PID` values are replaced by stable UUIDs through `anonymize.py`.
"""
import json
import os
import sys
from collections import Counter
from glob import glob
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from anonymize import ParticipantAnonymizer

REPO = Path(__file__).resolve().parents[2]

# The raw JATOS dumps carry participant identifiers and are not distributed
# with this repository. Point RAW_JATOS_DIR at a local copy.
RAW_DIR = Path(os.environ.get("RAW_JATOS_DIR", REPO / "data" / "raw-jatos"))

anon = ParticipantAnonymizer()

metadata = pd.read_csv(REPO / "data" / "manner-result-sentences.csv")

metadata = pd.melt(
    metadata,
    id_vars=[
        'verb', 'verb_type', 'propbank_sense', 'concreteness',
        'subject_noun_contentful', 'object_noun_contentful',
        'subject_noun_bleached', 'object_noun_bleached',
        'subject_noun_contentful_plural', 'object_noun_contentful_plural',
        'subject_noun_contentful_mass', 'object_noun_contentful_mass',
        'subject_noun_bleached_plural', 'object_noun_bleached_plural',
        'subject_noun_bleached_mass', 'object_noun_bleached_mass'
    ],
    value_name="sentence",
    var_name="condition",
    value_vars=[
        'sentence_contentful_episodic', 'sentence_bleached_episodic',
        'sentence_templatic_episodic'
    ]
)

metadata["condition"] = metadata.condition.str.replace("sentence_", "")

metadata["subject_noun"] = metadata[["condition", "subject_noun_contentful", "subject_noun_bleached"]].apply(
    lambda x: x.iloc[2] if "bleached" in x.iloc[0] else (x.iloc[1] if "contentful" in x.iloc[0] else "X"),
    axis=1
)
metadata["object_noun"] = metadata[["condition", "object_noun_contentful", "object_noun_bleached"]].apply(
    lambda x: x.iloc[2] if "bleached" in x.iloc[0] else (x.iloc[1] if "contentful" in x.iloc[0] else "Y"),
    axis=1
)

metadata["subject_noun_plural"] = metadata[["condition", "subject_noun_contentful_plural", "subject_noun_bleached_plural"]].apply(
    lambda x: x.iloc[2] if "bleached" in x.iloc[0] else (x.iloc[1] if "contentful" in x.iloc[0] else False),
    axis=1
)
metadata["object_noun_plural"] = metadata[["condition", "object_noun_contentful_plural", "object_noun_bleached_plural"]].apply(
    lambda x: x.iloc[2] if "bleached" in x.iloc[0] else (x.iloc[1] if "contentful" in x.iloc[0] else False),
    axis=1
)

metadata["subject_noun_mass"] = metadata[["condition", "subject_noun_contentful_mass", "subject_noun_bleached_mass"]].apply(
    lambda x: x.iloc[2] if "bleached" in x.iloc[0] else (x.iloc[1] if "contentful" in x.iloc[0] else False),
    axis=1
)
metadata["object_noun_mass"] = metadata[["condition", "object_noun_contentful_mass", "object_noun_bleached_mass"]].apply(
    lambda x: x.iloc[2] if "bleached" in x.iloc[0] else (x.iloc[1] if "contentful" in x.iloc[0] else False),
    axis=1
)

metadata = metadata.drop(
    columns=[
        "subject_noun_contentful", "subject_noun_bleached",
        "object_noun_contentful", "object_noun_bleached",
        'subject_noun_contentful_plural', 'object_noun_contentful_plural',
        'subject_noun_contentful_mass', 'object_noun_contentful_mass',
        'subject_noun_bleached_plural', 'object_noun_bleached_plural',
        'subject_noun_bleached_mass', 'object_noun_bleached_mass'
    ]
)

metadata["contentfulness"] = metadata.condition.map(lambda x: x.split("_")[0])
metadata["clause_type"] = metadata.condition.map(lambda x: x.split("_")[1])

metadata["propbank_sense"] = metadata[["contentfulness", "propbank_sense"]].apply(
    lambda x: x.iloc[1] if x.iloc[0] == "contentful" else x.iloc[0], axis=1
)

metadata["concreteness"] = metadata[["contentfulness", "concreteness"]].apply(
    lambda x: x.iloc[1] if x.iloc[0] == "contentful" else x.iloc[0], axis=1
)

metadata = metadata.drop_duplicates()

with open(REPO / "materials" / "src" / "proportion-items.json") as f:
    items = json.load(f)

data = []

max_count = {
    cond: 10 if "contentful" in cond else (20 if "bleached" in cond else 40)
    for cond in items
}
list_counts = Counter()

raw_files = sorted(glob(str(RAW_DIR / "jatos_results_data_*" / "*" / "*" / "*.txt")))
if not raw_files:
    raise SystemExit(f"No raw JATOS files under {RAW_DIR}. Set RAW_JATOS_DIR to a local copy.")

for fname in raw_files:
    with open(fname) as f:
        data_json = json.load(f)

        condition = None
        list_num = None

        for row in data_json:
            if row["trial_type"] == "survey-likert":
                item_id = next(iter(row["response"]))
                if condition is None:
                    for cond, lists in items.items():
                        for n, item_list in enumerate(lists):
                            if item_id in [r["item_id"] for r in item_list]:
                                condition = cond
                                list_num = n

                                list_counts[(condition, list_num)] += 1

                # Sessions from other experiments match no list.
                if condition is None:
                    break

                if list_counts[(condition, list_num)] > max_count[condition]:
                    break

                response = row["response"][item_id]
                contentfulness, _, _, sentence, preposition, numeral, duration = item_id.split("-")

                data.append(
                    [
                        anon.pseudonym(row["PROLIFIC_PID"]),
                        contentfulness,
                        list_num,
                        sentence,
                        preposition,
                        numeral,
                        duration,
                        response,
                        row["rt"]
                    ]
            )

data = pd.DataFrame(
    data,
    columns=["participant", "contentfulness", "list_num",
             "sentence", "preposition", "numeral", "duration",
             "response", "rt"]
)

data = pd.merge(metadata, data)

# Check that every list reached its participant quota.
list_counts = data[["condition", "contentfulness", "list_num", "participant"]].drop_duplicates()[["condition", "contentfulness", "list_num"]].value_counts().reset_index()

needs_more = list_counts[
    ((list_counts.contentfulness == "contentful") & (list_counts["count"] < 10)) |
    ((list_counts.contentfulness == "bleached") & (list_counts["count"] < 20)) |
    ((list_counts.contentfulness == "templatic") & (list_counts["count"] < 40))
]

if needs_more.shape[0]:
    needs_more = needs_more.copy()
    needs_more["needed"] = needs_more[["contentfulness", "count"]].apply(
        lambda x: 10 - x.iloc[1] if x.iloc[0] == "contentful" else (20 - x.iloc[1] if x.iloc[0] == "bleached" else 40 - x.iloc[1]),
        axis=1
    )

    lists_to_run = [
    {"condition": row.contentfulness, "list_num": row.list_num}
    for _, row in needs_more.iterrows()
    for _ in range(row.needed)
    ]

    print(f"{len(lists_to_run)} more participants are needed")
    print()
    print("Batch session data:")
    print()
    print(json.dumps({"lists_to_run": lists_to_run}, indent=4))

    preprocessed_fpath = REPO / "data" / "data-proportion-partial.csv"

    print(f"Only partial sample obtained. Dumping data to {preprocessed_fpath}")

else:
    preprocessed_fpath = REPO / "data" / "data-proportion.csv"

    print(f"Full sample obtained. Dumping data to {preprocessed_fpath}")

header = [
    'participant', 'verb_type',
    'verb', 'propbank_sense',
    'concreteness', 'contentfulness', 'clause_type',
    'condition', 'list_num',
    'subject_noun', 'object_noun',
    'subject_noun_plural', 'object_noun_plural',
    'subject_noun_mass', 'object_noun_mass',
    'sentence', 'preposition', 'numeral', 'duration',
    'response', 'rt'
]

data[header].to_csv(preprocessed_fpath, index=False)
anon.save()
print(f"Wrote {preprocessed_fpath}")
