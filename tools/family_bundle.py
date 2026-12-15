#!/usr/bin/env python3
"""Create or restore offline gzip parts; preserve exact raw family JSON bytes."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

RAW_PART_LIMIT = 64 * 2**20
COMPRESSED_PART_LIMIT = 90 * 2**20
FORMAT = 'meanders-raw-json-gzip-parts'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_hash(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def check_hash(value):
    require(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value), 'invalid SHA-256')


def partial_path(path):
    return path.with_name(path.name + '.partial.' + uuid.uuid4().hex)


def publish_json(path, record):
    partial = partial_path(path)
    with partial.open('x') as output:
        json.dump(record, output, indent=2)
        output.write('\n')
        output.flush()
        os.fsync(output.fileno())
    os.link(partial, path)


def pack(source, directory, *, cutoff, expected_raw_sha256, part_bytes=RAW_PART_LIMIT,
         compression_level=9):
    check_hash(expected_raw_sha256)
    require(type(cutoff) is int and cutoff in range(6, 27, 2), 'unsupported cutoff')
    require(type(part_bytes) is int and 0 < part_bytes <= RAW_PART_LIMIT, 'invalid raw part size')
    require(type(compression_level) is int and 1 <= compression_level <= 9, 'invalid compression level')
    directory = Path(directory)
    directory.mkdir()  # A failed attempt remains intact; use a new directory.
    raw_hash, offset, parts = hashlib.sha256(), 0, []
    with Path(source).open('rb') as input_file:
        while raw := input_file.read(part_bytes):
            raw_hash.update(raw)
            final = directory / f'part-{len(parts):06d}.bin.gz'
            partial = partial_path(final)
            with partial.open('xb') as output:
                with gzip.GzipFile(filename='', mode='wb', fileobj=output, mtime=0,
                                   compresslevel=compression_level) as compressor:
                    compressor.write(raw)
                output.flush()
                os.fsync(output.fileno())
            size = partial.stat().st_size
            require(size <= COMPRESSED_PART_LIMIT, 'compressed part exceeds distribution size limit')
            descriptor = {'index': len(parts), 'file': final.name, 'raw_offset': offset,
                          'raw_bytes': len(raw), 'raw_sha256': hashlib.sha256(raw).hexdigest(),
                          'compressed_bytes': size, 'compressed_sha256': file_hash(partial)}
            os.link(partial, final)
            parts.append(descriptor)
            offset += len(raw)
    require(parts and raw_hash.hexdigest() == expected_raw_sha256, 'empty input or raw checksum mismatch')
    manifest = {'schema_version': 1, 'kind': FORMAT, 'cutoff': cutoff, 'raw_bytes': offset,
                'raw_sha256': expected_raw_sha256, 'parts': parts,
                'scientific_validation_performed': False}
    require(len(json.dumps(manifest, indent=2).encode('ascii')) + 1 <= 16 * 2**20,
            'manifest too large; choose larger raw parts')
    publish_json(directory / 'manifest.json', manifest)
    return {'manifest_sha256': file_hash(directory / 'manifest.json'),
            'compression_level': compression_level,
            'raw_sha256': expected_raw_sha256, 'raw_bytes': offset, 'parts': len(parts),
            'compressed_bytes': sum(p['compressed_bytes'] for p in parts),
            'scientific_validation_performed': False}


def load_manifest(path, expected_sha256, max_raw_bytes):
    check_hash(expected_sha256)
    require(type(max_raw_bytes) is int and max_raw_bytes > 0, 'invalid restore size limit')
    path = Path(path)
    require(path.stat().st_size <= 16 * 2**20, 'manifest too large')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected_sha256, 'manifest checksum mismatch')
    manifest = json.loads(raw)
    require(manifest['schema_version'] == 1 and manifest['kind'] == FORMAT, 'unsupported bundle format')
    require(type(manifest['cutoff']) is int and manifest['cutoff'] in range(6, 27, 2), 'invalid cutoff')
    require(type(manifest['raw_bytes']) is int and 0 < manifest['raw_bytes'] <= max_raw_bytes,
            'bundle exceeds restore size limit')
    check_hash(manifest['raw_sha256'])
    require(isinstance(manifest['parts'], list) and manifest['parts'], 'empty parts list')
    offset = 0
    for index, part in enumerate(manifest['parts']):
        require(type(part['index']) is int and part['index'] == index
                and part['file'] == f'part-{index:06d}.bin.gz', 'invalid part identity or order')
        require(type(part['raw_offset']) is int and part['raw_offset'] == offset, 'raw coverage gap or overlap')
        require(type(part['raw_bytes']) is int and 0 < part['raw_bytes'] <= RAW_PART_LIMIT, 'invalid raw part size')
        require(type(part['compressed_bytes']) is int and 0 < part['compressed_bytes'] <= COMPRESSED_PART_LIMIT,
                'invalid compressed part size')
        check_hash(part['raw_sha256'])
        check_hash(part['compressed_sha256'])
        offset += part['raw_bytes']
    require(offset == manifest['raw_bytes'], 'incomplete raw byte coverage')
    return manifest


def restore(manifest_path, output, *, manifest_sha256, max_raw_bytes=64 * 2**30):
    manifest_path, output = Path(manifest_path), Path(output)
    manifest = load_manifest(manifest_path, manifest_sha256, max_raw_bytes)
    require(not os.path.lexists(output), 'refusing to overwrite restored output')
    partial = partial_path(output)
    whole_hash, whole_size = hashlib.sha256(), 0
    with partial.open('xb') as destination:
        for part in manifest['parts']:
            path = manifest_path.parent / part['file']
            require(path.resolve().parent == manifest_path.parent.resolve(), 'part escapes bundle directory')
            require(path.stat().st_size == part['compressed_bytes'], 'compressed part size mismatch')
            require(file_hash(path) == part['compressed_sha256'], 'compressed part checksum mismatch')
            digest, size = hashlib.sha256(), 0
            with gzip.open(path, 'rb') as source:
                while raw := source.read(2**20):
                    size += len(raw)
                    require(size <= part['raw_bytes'], 'decompressed part exceeds declared size')
                    digest.update(raw)
                    whole_hash.update(raw)
                    destination.write(raw)
            require(size == part['raw_bytes'] and digest.hexdigest() == part['raw_sha256'],
                    'raw part size or checksum mismatch')
            whole_size += size
        require(whole_size == manifest['raw_bytes'] and whole_hash.hexdigest() == manifest['raw_sha256'],
                'restored family checksum mismatch')
        destination.flush()
        os.fsync(destination.fileno())
    os.link(partial, output)
    return {'status': 'restored_exact_raw_bytes', 'raw_sha256': whole_hash.hexdigest(),
            'raw_bytes': whole_size, 'scientific_validation_performed': False}


def main():
    from meanders.growth_preflight import resource_guard
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--abort-mib', type=int, default=960)
    parser.add_argument('--max-seconds', type=float, default=600)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('pack')
    create.add_argument('--source', type=Path, required=True)
    create.add_argument('--directory', type=Path, required=True)
    create.add_argument('--cutoff', type=int, required=True)
    create.add_argument('--raw-sha256', required=True)
    create.add_argument('--part-mib', type=int, default=64)
    create.add_argument('--compression-level', type=int, choices=range(1, 10), default=9,
                        help='gzip level: 1 is fastest, 9 is the default')
    unpack = commands.add_parser('restore')
    unpack.add_argument('--manifest', type=Path, required=True)
    unpack.add_argument('--manifest-sha256', required=True)
    unpack.add_argument('--output', type=Path, required=True)
    unpack.add_argument('--max-raw-gib', type=int, default=64)
    args = parser.parse_args()
    try:
        with resource_guard(abort_bytes=args.abort_mib * 2**20, max_seconds=args.max_seconds):
            if args.command == 'pack':
                result = pack(args.source, args.directory, cutoff=args.cutoff,
                              expected_raw_sha256=args.raw_sha256, part_bytes=args.part_mib * 2**20,
                              compression_level=args.compression_level)
            else:
                result = restore(args.manifest, args.output, manifest_sha256=args.manifest_sha256,
                                 max_raw_bytes=args.max_raw_gib * 2**30)
        print(json.dumps(result))
        return 0
    except Exception as error:
        print(json.dumps({'status': 'failed_or_stopped', 'error': f'{type(error).__name__}: {error}'}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
