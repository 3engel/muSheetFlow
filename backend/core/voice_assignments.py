"""Persist voice assignments confirmed in the split dialog next to the generated PDFs.

Each generated voice PDF may have one sidecar in ``.voice-assignments/``. The sidecar
records the confirmed fields and the SHA-256 of the PDF it describes, so a later file
with the same name never inherits a stale confirmation.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, Field

ASSIGNMENT_FIELDS = ("instrument", "voice", "key", "clef")
_UNKNOWN_INSTRUMENTS = {"", "unknown", "unknown_instrument"}


class ConfirmedAssignment(BaseModel):
    instrument: str = Field(default="", max_length=200)
    voice: str = Field(default="", max_length=50)
    key: str = Field(default="", max_length=30)
    clef: str = Field(default="", max_length=50)


def normalize_assignment(value):
    """Return the stripped fields, or None when the instrument is still unresolved."""
    if value is None:
        return None
    if isinstance(value, BaseModel):
        value = value.model_dump()
    fields = {field: str(value.get(field) or "").strip() for field in ASSIGNMENT_FIELDS}
    if fields["instrument"].casefold() in _UNKNOWN_INSTRUMENTS:
        return None
    return fields


def _sidecar(project_path, filename):
    return Path(project_path) / ".voice-assignments" / f"{filename}.json"


def _file_digest(path):
    digest = sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def save_confirmed_assignment(project_path, filename, assignment, source=None, pages=None):
    fields = normalize_assignment(assignment)
    target = _sidecar(project_path, filename)
    if fields is None:
        target.unlink(missing_ok=True)
        return None
    record = {
        "version": 1,
        "assignment": fields,
        "sha256": _file_digest(Path(project_path) / filename),
        "source": source,
        "pages": pages,
    }
    target.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile("w", dir=target.parent, delete=False, encoding="utf-8") as staged:
        json.dump(record, staged, ensure_ascii=False, indent=2)
    os.replace(staged.name, target)
    return fields


def load_confirmed_assignment(project_path, filename):
    """Return the confirmed fields for an unchanged PDF, otherwise None."""
    path = _sidecar(project_path, filename)
    try:
        with path.open(encoding="utf-8") as stream:
            record = json.load(stream)
        fields = normalize_assignment(record.get("assignment"))
        if fields is None or record.get("sha256") != _file_digest(Path(project_path) / filename):
            return None
    except (OSError, ValueError, AttributeError):
        return None
    return fields


def delete_confirmed_assignment(project_path, filename):
    _sidecar(project_path, filename).unlink(missing_ok=True)
