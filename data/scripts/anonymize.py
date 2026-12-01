"""Map raw Prolific IDs to stable pseudonymous UUIDs.

Every script in this directory writes participant identifiers through
`pseudonym()`, so no raw `PROLIFIC_PID` is written to a CSV. Because a Prolific
ID is stable across studies, publishing one would allow cross-study linkage.
The UUIDs do not encode that identifier.

A persistent map from raw IDs to UUIDs keeps pseudonyms stable across reruns and
experiments. Because the map can re-identify participants, it is kept outside
the repository. Point `PARTICIPANT_ID_MAP` at its location:

    export PARTICIPANT_ID_MAP=~/private/supertelicity-participant-id-map.json

If the variable is unset, the map is `participant-id-map.json` in the current
directory, which `.gitignore` excludes. An unknown ID receives a new UUID,
which is added to the map, so rerunning after collecting more participants
extends the map rather than reassigning every UUID.

One map is shared across all three experiments, so a participant who took part
in more than one study has the same UUID in each.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

DEFAULT_MAP_NAME = "participant-id-map.json"


class ParticipantAnonymizer:
    """A persistent map from raw IDs to UUIDs, loaded once and written by `save()`."""

    def __init__(self, map_path: Path | str | None = None):
        if map_path is None:
            map_path = os.environ.get("PARTICIPANT_ID_MAP", DEFAULT_MAP_NAME)
        self.map_path = Path(map_path).expanduser()
        if self.map_path.exists():
            self._map = json.loads(self.map_path.read_text())
        else:
            self._map = {}
        self._minted = 0

    def pseudonym(self, raw_id: str) -> str:
        """Return this participant's UUID, creating one for a new participant."""
        raw_id = str(raw_id).strip()
        if raw_id not in self._map:
            self._map[raw_id] = str(uuid.uuid4())
            self._minted += 1
        return self._map[raw_id]

    def save(self) -> None:
        """Write the map, including any UUIDs created in this run."""
        self.map_path.parent.mkdir(parents=True, exist_ok=True)
        self.map_path.write_text(json.dumps(self._map, indent=2, sort_keys=True))
        print(
            f"participant map: {len(self._map)} people "
            f"({self._minted} new this run) -> {self.map_path}"
        )
