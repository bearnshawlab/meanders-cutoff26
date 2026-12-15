"""Distinct raw-resource and canonical family checksums, without copying JSON."""

import hashlib
import json

from meanders.cluster_bounds import primitive_family, representative_family
from meanders.family_resources import open_family_resource


def family_checksums(cutoff):
    raw = None
    if cutoff >= 12:
        with open_family_resource(cutoff) as handle:
            raw = hashlib.file_digest(handle, "sha256").hexdigest()
    canonical = hashlib.sha256()
    encoder = json.JSONEncoder(separators=(",", ":"))
    for chunk in encoder.iterencode([representative_family(cutoff), primitive_family(cutoff)]):
        canonical.update(chunk.encode("ascii"))
    return {"family_file_sha256": raw, "family_sha256": canonical.hexdigest()}
