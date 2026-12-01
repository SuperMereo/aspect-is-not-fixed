# Aspect is not a fixed property of linguistic expressions

Companion repository for White, Grimm, & Glass (2026), *Aspect is not
a fixed property of linguistic expressions*, Experiments in Linguistic
Meaning (ELM) 2026.

The paper asks whether fixing a verb's sense also fixes its telicity and
durativity. We argue that aspect varies within a sense and that this
variation predicts how speakers rate two event descriptions for similarity.

This repository contains the LaTeX source, the jsPsych source for three
behavioral experiments, the cleaned trial-level data, and an R Jupyter
notebook that runs the models and writes the figures. The analysis entry point
is
[`analysis/reproduce.ipynb`](https://github.com/SuperMereo/aspect-is-not-fixed/blob/main/analysis/reproduce.ipynb),
which the paper cites as the analysis code.

## Contents

| Path | Contents |
|---|---|
| [`paper/`](paper/) | LaTeX source of the paper, as a submodule on Overleaf |
| [`materials/`](materials/) | jsPsych source for the three behavioral experiments, and the scripts that regenerate the stimulus lists from `data/manner-result-sentences.csv` (see [`materials/README.md`](materials/README.md)) |
| [`data/`](data/) | Cleaned trial-level CSVs and the verb/sentence inventory (see [`data/README.md`](data/README.md) for column-by-column documentation) |
| [`data/scripts/`](data/scripts/) | The scripts that build those CSVs from the raw JATOS output, with participant anonymization, and the script that builds the PropBank sense distribution from OntoNotes (see [`data/scripts/README.md`](data/scripts/README.md)) |
| [`metadata/`](metadata/) | The dataset's Layers (`pub.layers.*`) and chive (`pub.chive.*`) ATProto records, and the scripts that generate, check, and publish them (see [`metadata/README.md`](metadata/README.md)) |
| [`analysis/reproduce.ipynb`](analysis/reproduce.ipynb) | R Jupyter notebook ordered by paper section. It fits the models, computes the derived measures, and writes the figures (see [`analysis/README.md`](analysis/README.md)). |
| [`docker/`](docker/) | Docker image used for all analyses: R 4.6 with brms, ordbetareg, cmdstanr, and tidyverse, plus Python and Node for the scripts in `data/scripts/` and `materials/scripts/` |
| [`figures/`](figures/) | The four figures cited in the paper (PDF and PNG), written here by the notebook |

## Quick start

### Read the paper

The paper is [on chive](https://chive.pub/eprints/at%3A%2F%2Fdid%3Aplc%3A34mbm5v3umztwvvgnttvcz6e%2Fpub.chive.eprint.submission%2F3n35m52m6ls2h). To build it from
the LaTeX source in `paper/`:

```bash
cd paper && latexmk -pdf -bibtex main.tex
```

### Reproduce the analyses

All analyses run inside the docker container under
[`docker/`](https://github.com/SuperMereo/aspect-is-not-fixed/tree/main/docker):

```bash
cd docker && docker compose up -d
```

Jupyter is then at http://localhost:8888 with no token.

Open
[`analysis/reproduce.ipynb`](https://github.com/SuperMereo/aspect-is-not-fixed/blob/main/analysis/reproduce.ipynb)
in the browser and run the cells top to bottom. The notebook sections
correspond to the paper sections:

| Paper section | Notebook section |
|---|---|
| §2 Experiment 1a: A cloze diagnostic for telicity | Fit, then Figure 1 |
| §3 Experiment 1b: A temporal-overlap diagnostic for durativity | Fit, then Figure 2 |
| §4 Deriving per-pair aspectual match | Per-sentence logits, per-pair aspectual match, then Figure 3 |
| §5 Experiment 2: Sense similarity | Same-sense scores, ordered-beta fit, then Figure 4 |
| §6 Discussion: responses with the adverbial held fixed | Agreement among Experiment 1b responses to the same sentence under the same preposition |

`brms` fits cache to `analysis/fits/` and derived measures cache to
`analysis/cache/`. Neither is tracked, so a first run from a clean
checkout refits every model, though subsequent runs skip any cell whose
upstream `.rds` already exists. That first run takes roughly 9 to 11 hours
on an 8-core M-series Mac, of which the similarity fit accounts for about
half.

### Replicate the behavioral experiments

Full instructions, including JATOS deployment and the
stimulus-regeneration pipeline, are in
[`materials/README.md`](https://github.com/SuperMereo/aspect-is-not-fixed/blob/main/materials/README.md).

### Load the data with lairs

The data are also published as [Layers](https://layers.pub) records on
`repo.layers.pub`, divided among accounts under
`aspect-is-not-fixed.eng.repo.factslab.io` by record type
(see [`metadata/README.md`](metadata/README.md)). They can be read with
[lairs](https://pypi.org/project/lairs/), which the commands below were
checked against (version 0.10.5).

```bash
pip install lairs
lairs toc aspect-is-not-fixed.eng.repo.factslab.io --counts
lairs datasets corpus.aspect-is-not-fixed.eng.repo.factslab.io
```

The responses are in the `judgment` account. This loads them and splits them
into the seven experiment conditions:

```python
import httpx
from lairs.atproto.pds import PdsClient
from lairs.data.judgment import JudgmentStudy, load_judgment_study
from lairs.records import judgment

pds = PdsClient("https://repo.layers.pub", client=httpx.Client(timeout=120))
pooled = load_judgment_study(
    "at://judgment.aspect-is-not-fixed.eng.repo.factslab.io",
    source="pds", pds_client=pds,
)

studies = {}
for uri in pooled.pool.uris():
    if isinstance(pooled.pool.get(uri), judgment.ExperimentDef):
        studies[uri] = JudgmentStudy.new(uri)
for uri in pooled.pool.uris():
    record = pooled.pool.get(uri)
    if isinstance(record, judgment.JudgmentSet):
        studies[str(record.experimentRef)].add_record(uri, record)
    else:
        for study in studies.values():
            if not isinstance(record, judgment.ExperimentDef) or uri == study.uri:
                study.add_record(uri, record)

for study in studies.values():
    print(study.experiment.name, study.to_arrow().num_rows)
```

Each table has one row per response, with the participant, the item and its
text, the response, and the response time. The rows are those of the CSVs in
`data/`: 5,380 for Experiment 1a, 10,340 for Experiment 1b, and 12,416 for
Experiment 2. In Experiment 1a, the numeral and the unit of time are in
`study.region_responses()`. The split is needed because lairs 0.10.5 loads
every experiment in the account even when it is given one experiment's URI
([layers-pub/lairs#32](https://github.com/layers-pub/lairs/pull/32) fixes
this).

To keep a local copy, pinned to the published records' content IDs:

```bash
lairs pull-dataset \
  at://corpus.aspect-is-not-fixed.eng.repo.factslab.io/pub.layers.corpus.corpus/90b718bd94108f028b5a5419 \
  --into aspect-is-not-fixed --with-annotations --tag v1
lairs verify-pin aspect-is-not-fixed
```

The stimuli then load without network access:

```python
import lairs

corpus = lairs.load_corpus(
    "at://corpus.aspect-is-not-fixed.eng.repo.factslab.io/pub.layers.corpus.corpus/90b718bd94108f028b5a5419",
    source="repo", cache_dir="aspect-is-not-fixed",
)
print(len(corpus.expressions))  # 3516
```

## What is not tracked

Files that can be regenerated from the tracked source are not tracked
(see `.gitignore`):

- `paper/main.{aux,bbl,log,...}`: LaTeX build intermediates.
- `materials/node_modules/`, `materials/.jspsych-builder/`,
  `materials/packaged/`: npm and jspsych-builder outputs.
- `materials/src/{cloze,proportion,similarity}-items.json`: generated
  by the scripts in `materials/scripts/`.
- `analysis/fits/`, `analysis/cache/`: brms model caches and derived
  measures.
- `metadata/.venv/`, `metadata/node_modules/`: the Python and npm
  environments of the metadata scripts.
- `data/raw-jatos/` and the participant re-identification map: the raw
  JATOS dumps carry Prolific IDs and are not published.

## Citation

```bibtex
@inproceedings{white_aspect_2026,
  author    = {White, Aaron Steven and Grimm, Scott and Glass, Lelia},
  title     = {Aspect is not a fixed property of linguistic expressions},
  booktitle = {Proceedings of Experiments in Linguistic Meaning (ELM)},
  year      = {2026}
}
```

`CITATION.cff` contains the same metadata in citation-file format.

## License

- The code (`analysis/`, `materials/`, `docker/`, `paper/`, the scripts in
  `data/scripts/`, and the scripts in `metadata/scripts/`) is licensed under
  MIT (see `LICENSE`).
- The data (the CSVs and inventories in `data/`, and the generated records in
  `metadata/layers/` and `metadata/chive/`) are licensed under CC-BY-SA-4.0
  (see `data/LICENSE`).
