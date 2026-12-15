"""Open exact family JSON bytes from plain or gzip-packaged resources.

The raw-file hash convention always refers to decompressed JSON bytes.
Compressed-storage hashes belong in distribution metadata, separately.
"""

from contextlib import contextmanager
import gzip
from importlib.resources import files


@contextmanager
def open_family_resource(cutoff):
    package = files("meanders")
    plain = package.joinpath(f"data/cluster_family{cutoff}.json")
    compressed = package.joinpath(f"data/cluster_family{cutoff}.json.gz")
    if plain.is_file():
        with plain.open("rb") as handle:
            yield handle
    elif compressed.is_file():
        with compressed.open("rb") as source:
            with gzip.GzipFile(fileobj=source, mode="rb") as handle:
                yield handle
    else:
        raise FileNotFoundError(f"missing cutoff-{cutoff} family resource (.json or .json.gz)")
