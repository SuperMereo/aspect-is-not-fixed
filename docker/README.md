# Docker environment

A single image contains R 4.6, brms, ordbetareg, tidyverse, and CmdStan for
running [`analysis/reproduce.ipynb`](../analysis/reproduce.ipynb).
The image also contains Python with pandas and scipy, plus Node, for the
data-preparation and stimulus-generation scripts in
[`data/scripts/`](../data/scripts/README.md) and
[`materials/scripts/`](../materials/README.md). The Layers metadata scripts in
[`metadata/`](../metadata/README.md) use their own environment (see section 6).

The base image is pinned by digest, so a rebuild reproduces the same R 4.6.1
and the same CRAN-as-apt package snapshot even after the `rocker/r2u:noble`
tag moves. The analysis can be run natively, but brms fits depend on the Stan
version, and the runtimes and cached `.rds` files described elsewhere assume
this image.

The image has one Jupyter kernel, R 4.6 (brms). If the kernel picker offers
anything else, the session is not running in the container.

---

## 1. Prerequisites

- Docker Desktop 4.30+ (macOS/Windows) or Docker Engine 24+ with the Compose v2 plugin (Linux).
- ~4 GB free disk for the image.
- ~4 GB free RAM. Stan sampling uses more if it is available.

Check:

```bash
docker --version
docker compose version
```

---

## 2. Build

From the repository root:

```bash
cd docker
docker compose build
```

The first build takes 10–20 minutes (downloads CmdStan, brms binaries).
Subsequent builds are cached.

To rebuild from scratch:

```bash
docker compose build --no-cache
```

---

## 3. Run

```bash
docker compose up
```

Jupyter is at http://localhost:8888 with no token (see the security note
below).

To stop: `Ctrl-C`, or in another terminal `docker compose down`.

To run detached and follow the logs:

```bash
docker compose up -d
docker compose logs -f
```

Shell into the running container (for `Rscript`, debugging):

```bash
docker compose exec aspectual-similarity bash
```

### Security note

The default command launches Jupyter with no token and no password bound
to `0.0.0.0:8888` inside the container. The Compose mapping,
`127.0.0.1:8888:8888`, publishes that port only on the host's loopback
interface. Changing it to `8888:8888` would expose the server on every host
interface, so do so only on a trusted machine and network.

---

## 4. Write access to the repo

The repository is bind-mounted at `/workspace`:

```yaml
volumes:
  - ..:/workspace
```

Anything the notebook writes under `/workspace/...` is written to the working
tree on the host: `analysis/fits/*.rds`, `analysis/cache/*.rds`, and
`figures/*.{pdf,png}`.

### Ownership

- On macOS/Windows Docker Desktop, ownership is mapped automatically.
- On Linux, the container runs as root by default. Either `sudo chown -R $USER:$USER ../figures` afterwards, or uncomment the `user:` line in `docker/docker-compose.yml` and export the host IDs:
    ```bash
    export HOST_UID=$(id -u) HOST_GID=$(id -g)
    docker compose up
    ```

---

## 5. Notebook

Open [`analysis/reproduce.ipynb`](../analysis/reproduce.ipynb) and select the
R 4.6 (brms) kernel. The notebook is ordered by paper section. Run cells
top to bottom. See [`analysis/README.md`](../analysis/README.md) for inputs,
outputs, and runtime.

### CmdStan

CmdStan is preinstalled at `/opt/cmdstan` and registered with `cmdstanr`. brms
uses its default `rstan` backend. Pass `backend = "cmdstanr"` per fit for
faster compiles.

---

## 6. Other scripts

The Python data-preparation and stimulus-generation scripts run in the same
image. Use `docker compose run --rm` for a single run, or `docker compose exec`
against an already-running container:

```bash
# Rebuild the cloze stimulus lists
docker compose run --rm aspectual-similarity \
    python3 materials/scripts/make_items_json.py
```

The scripts that read the raw JATOS dumps or the OntoNotes tarball need those
inputs mounted, since neither is distributed. See
[`data/scripts/README.md`](../data/scripts/README.md).

The Layers metadata scripts are not run in this image. They need Python 3.14
with the lairs versions pinned in `metadata/requirements.lock`, and Node with
the `@atproto/lexicon` version pinned in `metadata/package.json`. On the host,
from the repository root:

```bash
cd metadata
uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -r requirements.lock
npm ci
.venv/bin/python scripts/generate_metadata.py   # writes layers/ and chive/
.venv/bin/python scripts/check_metadata.py      # also runs scripts/validate_lexicons.mjs
```

`check_metadata.py` reads the chive lexicons from `~/chive/lexicons`, or from
the directory in `CHIVE_LEXICONS` if it is set. See
[`metadata/README.md`](../metadata/README.md).

---

## 7. Common operations

```bash
# Rebuild after editing the Dockerfile
docker compose build

# Tail the Jupyter log
docker compose logs -f

# Open a shell to install ad-hoc packages
docker compose exec aspectual-similarity bash
#   R -e 'install.packages("foo")'

# Wipe the brms compiled-model cache
docker compose down -v
```

---

## 8. Troubleshooting

| Symptom                                                        | Fix                                                                                       |
|----------------------------------------------------------------|-------------------------------------------------------------------------------------------|
| `Port 8888 already in use`                                     | Change the host side of the mapping in `docker-compose.yml`, e.g. `"127.0.0.1:8899:8888"`. |
| R kernel missing from the picker                               | The IRkernel install step failed. `docker compose build --no-cache` and watch the output. |
| brms model recompiles every notebook run                       | Ensure the `r-cache` named volume is mounted (default). Inspect with `docker volume ls`.  |
| `Permission denied` writing under the repo (Linux)             | See the Ownership section above; switch to `user: "$HOST_UID:$HOST_GID"`.                 |
| Stan complains about `/dev/shm`                                | Increase `shm_size` in `docker-compose.yml` (default 2 GB).                               |
