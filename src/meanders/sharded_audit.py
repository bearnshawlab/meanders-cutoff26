"""Experimental bounded-memory word audits, separate from certificate acceptance.

Inputs use the C++ export layout or the packaged pretty-printed layout, not
arbitrary JSON layouts. Workers stream JSONL shards; the reducer checks the
whole ordered family and uses a disk-backed primitive reflection index.
Receipts are trusted local execution records, not cryptographic proof of work.
"""

from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import uuid

from meanders import word_families as oracle

KINDS = ("representatives", "primitives")
MAX_LINE = 4096


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def file_hash(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def identity():
    return {"schema_version": 1, "python": sys.version,
            "oracle_sha256": file_hash(oracle.__file__),
            "sharded_audit_sha256": file_hash(__file__)}


def publish_json(path, record):
    """Exclusive publication; retain partials, including after interruption."""
    path = Path(path)
    require(not os.path.lexists(path), "refusing to overwrite output")
    partial = path.with_name(path.name + ".partial." + uuid.uuid4().hex)
    with partial.open("xb") as handle:
        handle.write(encoded(record) + b"\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.link(partial, path)


class FamilyDigest:
    """Exactly the legacy compact JSON digest of [words, primitives]."""

    def __init__(self):
        self.hash = hashlib.sha256(b"[[")
        self.kind = KINDS[0]
        self.counts = dict.fromkeys(KINDS, 0)

    def add(self, kind, item):
        if kind != self.kind:
            require(self.kind == KINDS[0] and kind == KINDS[1], "family order changed")
            self.hash.update(b"],[")
            self.kind = kind
        if self.counts[kind]:
            self.hash.update(b",")
        self.hash.update(encoded(item))
        self.counts[kind] += 1

    def finish(self):
        result = self.hash.copy()
        if self.kind == KINDS[0]:
            result.update(b"],[")
        result.update(b"]]")
        return result.hexdigest()


def exported_records(path, cutoff, raw_hash):
    """Strict streaming adapter for the reviewed C++ export layout."""
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rb") as source:
        def line():
            value = source.readline(MAX_LINE + 1)
            require(value and len(value) <= MAX_LINE, "truncated or oversized export line")
            raw_hash.update(value)
            return value.strip()

        require(line() == b"{", "expected export object")
        match = re.fullmatch(rb'"cutoff"\s*:\s*(\d+)\s*,', line())
        require(match is not None and int(match[1]) == cutoff, "cutoff mismatch")
        for kind, ending in ((KINDS[0], b"],"), (KINDS[1], b"]")):
            require(line() == ('"' + kind + '": [').encode(), "expected family array")
            previous_comma = True
            count = 0
            while True:
                value = line()
                if value == ending:
                    require(count > 0 and not previous_comma, "empty array or trailing comma")
                    break
                require(previous_comma, "missing array comma")
                if kind == KINDS[1] and value == b"[":
                    displacement, word, closing = line(), line(), line()
                    require(displacement.endswith(b",") and closing in (b"]", b"],"),
                            "invalid multiline primitive")
                    value = b"[" + displacement + word + closing
                previous_comma = value.endswith(b",")
                if previous_comma:
                    value = value[:-1]
                yield kind, json.loads(value)
                count += 1
        require(line() == b"}", "expected export object end")
        while value := source.read(65536):
            raw_hash.update(value)
            require(not value.strip(), "trailing export content")


def word_of(kind, item, cutoff):
    if kind == KINDS[0]:
        word = item
    else:
        require(isinstance(item, list) and len(item) == 2 and type(item[0]) is int,
                "invalid primitive record")
        word = item[1]
    require(isinstance(word, str) and 0 < len(word) <= cutoff and not set(word) - set("UDLR"),
            "invalid word syntax or length")
    return word


def fingerprint(source, cutoff):
    """Observe an export's hashes/counts without claiming validity or completeness."""
    require(type(cutoff) is int and cutoff in range(6, 27, 2), "unsupported cutoff")
    digest, raw = FamilyDigest(), hashlib.sha256()
    for kind, item in exported_records(source, cutoff, raw):
        word_of(kind, item, cutoff)
        digest.add(kind, item)
    return {"cutoff": cutoff, "family_file_sha256": raw.hexdigest(),
            "family_sha256": digest.finish(), "counts": digest.counts,
            "graph_audit_completed": False, "growth_bound_certified": False}


def prepare(source, directory, *, cutoff, raw_sha256, family_sha256, shard_size=100000,
            prefix_certificate=None):
    require(type(cutoff) is int and cutoff in range(6, 27, 2), "pilot supports cutoffs 6 through 26 only")
    require(type(shard_size) is int and shard_size > 0, "shard size must be positive")
    prefix = None
    if cutoff in (8, 10) and prefix_certificate is None:
        from meanders.cluster_bounds import representative_family, primitive_family
        from meanders.family_provenance import family_checksums
        prefix = {"cutoff": cutoff - 2,
                  "family_sha256": family_checksums(cutoff - 2)["family_sha256"],
                  "counts": {KINDS[0]: len(representative_family(cutoff - 2)),
                             KINDS[1]: len(primitive_family(cutoff - 2))},
                  "source": "built-in small family"}
    if prefix_certificate is not None:
        raw = Path(prefix_certificate).read_bytes()
        record = json.loads(raw)
        require(record["cutoff"] == cutoff - 2, "prefix must be the preceding cutoff")
        prefix = {"cutoff": record["cutoff"], "family_sha256": record["family_sha256"],
                  "counts": {KINDS[0]: record["representatives"], KINDS[1]: record["primitive_jumps"]},
                  "certificate_sha256": hashlib.sha256(raw).hexdigest()}
    require(cutoff == 6 or prefix is not None, "preceding certificate required for nesting")
    directory = Path(directory)
    directory.mkdir()  # Refuse existing runs; fresh verification gets fresh receipts.
    digest, raw_hash = FamilyDigest(), hashlib.sha256()
    shards, handle, current = [], None, None

    def finish_shard():
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        partial = directory / (current["file"] + ".partial")
        current["sha256"] = file_hash(partial)
        os.link(partial, directory / current["file"])
        shards.append(current)

    try:
        for kind, item in exported_records(source, cutoff, raw_hash):
            word_of(kind, item, cutoff)
            if current is None or current["kind"] != kind or current["stop"] - current["start"] == shard_size:
                if handle is not None:
                    finish_shard()
                current = {"index": len(shards), "kind": kind, "start": digest.counts[kind],
                           "stop": digest.counts[kind], "file": f"shard-{len(shards):06d}.jsonl"}
                handle = (directory / (current["file"] + ".partial")).open("xb")
            handle.write(encoded(item) + b"\n")
            current["stop"] += 1
            digest.add(kind, item)
        if handle is not None:
            finish_shard()
        require(raw_hash.hexdigest() == raw_sha256, "raw family checksum mismatch")
        require(digest.finish() == family_sha256, "canonical family checksum mismatch")
        manifest = {"schema_version": 1, "run_id": str(uuid.uuid4()), "audit_identity": identity(),
                    "cutoff": cutoff, "family_file_sha256": raw_sha256, "family_sha256": family_sha256,
                    "counts": digest.counts, "prefix": prefix, "shards": shards}
        publish_json(directory / "manifest.json", manifest)
        return file_hash(directory / "manifest.json")
    finally:
        if handle is not None:
            handle.close()


def load_manifest(path, expected_sha256):
    path = Path(path)
    require(path.stat().st_size <= 16 * 2**20, "manifest too large")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected_sha256, "manifest checksum mismatch")
    m = json.loads(raw)
    require(m["schema_version"] == 1 and m["audit_identity"] == identity(), "stale audit identity or schema")
    require(m["cutoff"] in range(6, 27, 2), "unsupported cutoff")
    counts, previous_kind = dict.fromkeys(KINDS, 0), KINDS[0]
    for index, shard in enumerate(m["shards"]):
        kind = shard["kind"]
        require(kind in KINDS and not (previous_kind == KINDS[1] and kind == KINDS[0]), "reordered shards")
        require(shard["index"] == index and shard["file"] == f"shard-{index:06d}.jsonl", "invalid shard identity")
        require(type(shard["start"]) is int and type(shard["stop"]) is int
                and shard["start"] == counts[kind] and shard["stop"] > shard["start"], "coverage gap or overlap")
        counts[kind] = shard["stop"]
        previous_kind = kind
    require(counts == m["counts"] and all(counts.values()), "incomplete family coverage")
    return m


def shard_records(directory, shard, cutoff):
    path = Path(directory) / shard["file"]
    require(path.resolve().parent == Path(directory).resolve(), "shard escapes run directory")
    digest, count = hashlib.sha256(), 0
    with path.open("rb") as handle:
        while raw := handle.readline(MAX_LINE + 1):
            require(len(raw) <= MAX_LINE and raw.endswith(b"\n"), "invalid shard line")
            digest.update(raw)
            item = json.loads(raw)
            word_of(shard["kind"], item, cutoff)
            count += 1
            yield item
    require(digest.hexdigest() == shard["sha256"], "shard checksum mismatch")
    require(count == shard["stop"] - shard["start"], "shard count mismatch")


def receipt_record(manifest_sha256, shard):
    return {"schema_version": 1, "status": "passed_shard_graph_audit",
            "manifest_sha256": manifest_sha256, "shard": shard, "audit_identity": identity()}


def audit_shard(manifest_path, manifest_sha256, index):
    m = load_manifest(manifest_path, manifest_sha256)
    require(type(index) is int and 0 <= index < len(m["shards"]), "invalid shard index")
    shard = m["shards"][index]
    directory = Path(manifest_path).parent
    receipt = directory / f"receipt-{index:06d}.json"
    expected = receipt_record(manifest_sha256, shard)
    if receipt.exists():
        require(json.loads(receipt.read_text()) == expected, "receipt does not match this run")
        for _ in shard_records(directory, shard, m["cutoff"]):
            pass
        return "resumed_completed_shard"
    try:
        for number, item in enumerate(shard_records(directory, shard, m["cutoff"]), 1):
            word = word_of(shard["kind"], item, m["cutoff"])
            if shard["kind"] == KINDS[0]:
                valid = oracle.minimal_submeander(word) and oracle.only_lateral_shift_factors(word)
            else:
                displacement = item[0]
                valid = (word.startswith("U") and word.endswith("D")
                         and oracle.graph_effect(word)[0] == displacement
                         and not any(oracle.graph_effect(word[:end])[0] is not None for end in range(1, len(word)))
                         and oracle.only_lateral_shift_factors(word))
            require(valid, f"invalid {shard['kind']} word at index {shard['start'] + number - 1}")
            if number % 2000 == 0:
                oracle.graph_effect.cache_clear()
        publish_json(receipt, expected)
        return "audited"
    finally:
        oracle.graph_effect.cache_clear()


def reduce_audit(manifest_path, manifest_sha256, output):
    m = load_manifest(manifest_path, manifest_sha256)
    directory, output = Path(manifest_path).parent, Path(output)
    require(not os.path.lexists(output) and not os.path.lexists(str(output) + ".partial"), "output already exists")
    database = output.with_name(output.name + ".sqlite")
    with database.open("xb"):
        pass  # Retain disk index after failure or success; never overwrite it.
    digest, prefix_digest = FamilyDigest(), FamilyDigest()
    last = dict.fromkeys(KINDS)
    prefix = m["prefix"]
    require(m["cutoff"] == 6 or prefix is not None, "missing nesting reference")
    if prefix is not None:
        require(prefix["cutoff"] == m["cutoff"] - 2, "wrong prefix cutoff")
    with closing(sqlite3.connect(database)) as db:
        db.execute("PRAGMA cache_size=-16384")
        db.execute("PRAGMA temp_store=FILE")
        db.execute("CREATE TABLE primitives(word TEXT PRIMARY KEY, displacement INTEGER, reflected TEXT) WITHOUT ROWID")
        for shard in m["shards"]:
            receipt = directory / f"receipt-{shard['index']:06d}.json"
            require(json.loads(receipt.read_text()) == receipt_record(manifest_sha256, shard), "missing or stale receipt")
            kind = shard["kind"]
            for item in shard_records(directory, shard, m["cutoff"]):
                word = word_of(kind, item, m["cutoff"])
                key = (len(word), word)
                require(last[kind] is None or key > last[kind], "duplicate or out-of-order word")
                last[kind] = key
                if prefix is not None:
                    if digest.counts[kind] < prefix["counts"][kind]:
                        require(len(word) <= prefix["cutoff"], "prefix length mismatch")
                        prefix_digest.add(kind, item)
                    else:
                        require(len(word) > prefix["cutoff"], "missing lower-cutoff prefix words")
                digest.add(kind, item)
                if kind == KINDS[1]:
                    db.execute("INSERT INTO primitives VALUES (?,?,?)", (word, item[0], word.translate(str.maketrans("LR", "RL"))))
            db.commit()
        require(digest.counts == m["counts"] and digest.finish() == m["family_sha256"], "whole family checksum mismatch")
        if prefix is not None:
            require(prefix_digest.counts == prefix["counts"] and prefix_digest.finish() == prefix["family_sha256"], "prefix checksum mismatch")
        missing = db.execute("SELECT 1 FROM primitives p LEFT JOIN primitives r ON r.word=p.reflected AND r.displacement=-p.displacement WHERE r.word IS NULL LIMIT 1").fetchone()
        require(missing is None, "primitive reflection closure failed")
    result = {"status": "passed_sharded_word_audit_not_a_certificate", "schema_version": 1,
              "manifest_sha256": manifest_sha256, "audit_identity": identity(),
              "cutoff": m["cutoff"], "family_sha256": m["family_sha256"],
              "family_file_sha256": m["family_file_sha256"], "counts": digest.counts,
              "global_order_uniqueness_reflection_and_nesting_passed": True,
              "growth_bound_certified": False, "matching_word_pairs_checked": 0}
    publish_json(output, result)
    return result
