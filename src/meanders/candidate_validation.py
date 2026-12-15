"""Bind a staged candidate to completed computation and recheck exact gates.

The expected candidate hash must come from a completed-stage receipt or a
successful retained final-stage profile, never from the candidate itself.
These are integrity checks on trusted local execution records, not a new
proof-of-execution mechanism or a substitute for fresh numerical solves.
"""

from fractions import Fraction
import hashlib
import json
from pathlib import Path

from meanders.sharded_audit import file_hash, require


def validate_candidate(directory, run_sha256, run, *, expected_candidate_sha256,
                       checkpoint_sha256=None, setup_sha256=None):
    directory = Path(directory)
    raw = (directory / 'candidate.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected_candidate_sha256,
            'candidate checksum does not match completed computation')
    record = json.loads(raw)
    p = run['parameters']
    require(record['schema_version'] == 1
            and record['model'] == 'scc-residual-grouped-finite-shift-grammar',
            'unsupported staged candidate schema or model')
    for field, parameter in (('cutoff', 'cutoff'), ('bits', 'bits'), ('max_jumps', 'max_jumps'),
                             ('substitution_rounds', 'rounds'), ('iterations', 'iterations')):
        require(type(record[field]) is int and record[field] == p[parameter],
                f'candidate {field} does not match numerical run')
    radius = Fraction(record['radius'])
    require(radius > 0 and radius == Fraction(p['radius']), 'candidate radius does not match numerical run')
    require(record['family_sha256'] == run['family']['family_sha256'], 'candidate family mismatch')
    audit_path = directory / 'audit.json'
    require(file_hash(audit_path) == run['audit_result_sha256'], 'audit result changed')
    audit = json.loads(audit_path.read_text())
    require(audit['manifest_sha256'] == run['audit_manifest_sha256'], 'audit manifest mismatch')
    require(record['representatives'] == audit['counts']['representatives']
            and record['primitive_jumps'] == audit['counts']['primitives'], 'candidate counts mismatch')
    setup_path = directory / 'setup.json'
    if setup_sha256 is not None:
        require(file_hash(setup_path) == setup_sha256, 'setup changed after completion')
    setup = json.loads(setup_path.read_text())
    require(setup['run_sha256'] == run_sha256 and setup['status'] == 'passed_staged_setup'
            and setup['all_block_norms_below_one'] is True, 'matching successful setup required')
    require(record['representatives'] + record['auxiliary_prefix_sums'] == setup['coordinates']
            and record['grouped_operator_edges'] == setup['operator_edges'], 'candidate operator shape mismatch')

    upper = Fraction(record['claimed_mu_upper'])
    scaled = Fraction(10**6, 1) / radius**2
    outward = Fraction(-(-scaled.numerator // scaled.denominator), 10**6)
    require(upper == outward and upper * radius**2 >= 1, 'candidate outward bound inequality failed')
    endpoints = {}
    for name in ('denominator', 'derivative_majorant'):
        lo, hi = (int(record[name][key]) for key in ('lower_numerator', 'upper_numerator'))
        require(lo <= hi, f'invalid {name} interval')
        endpoints[name] = lo, hi
    require(endpoints['denominator'][0] > 0, 'candidate denominator is not positive')
    require(Fraction(endpoints['derivative_majorant'][1], 1 << p['bits']) < 4,
            'candidate derivative inequality failed')

    stages = ('cluster', 'majorant', 'majorant_derivative')
    require(set(record['solves']) == set(stages), 'candidate solve coverage mismatch')
    if checkpoint_sha256 is not None:
        require(set(checkpoint_sha256) == set(stages), 'completion checkpoint coverage mismatch')
    for stage in stages:
        path = directory / (stage + '.json')
        if checkpoint_sha256 is not None:
            require(file_hash(path) == checkpoint_sha256[stage], 'checkpoint metadata changed after completion')
        checkpoint = json.loads(path.read_text())
        require(checkpoint['schema_version'] == 1 and checkpoint['stage'] == stage
                and checkpoint['run_sha256'] == run_sha256, 'missing or foreign solve checkpoint')
        layout = checkpoint['layout']
        require(all(type(layout[key]) is int for key in ('bits', 'size', 'width'))
                and layout['bits'] == p['bits'] and layout['size'] == setup['coordinates']
                and layout['width'] > 0, 'checkpoint shape or precision mismatch')
        vector = directory / checkpoint['vector_file']
        require(vector.resolve().parent == directory.resolve()
                and vector.name.startswith(stage + '.bin.'), 'checkpoint path escapes run or stage')
        require(vector.stat().st_size == 2 * layout['width'] * layout['size']
                and file_hash(vector) == checkpoint['vector_sha256'], 'checkpoint vector changed after computation')
        proof = record['solves'][stage]
        require(proof == checkpoint['solution'], 'candidate solve proof does not match checkpoint')
        require(proof['operator_sign'] == (1 if stage == 'cluster' else -1), 'candidate operator sign mismatch')
        for block in proof['cyclic_blocks']:
            q, residual, error = (Fraction(block[key]) for key in ('norm_upper', 'residual_upper', 'error_upper'))
            require(0 <= q < 1 and residual >= 0 and error == residual / (1 - q),
                    'candidate contraction or residual inequality failed')
            require(block['iterations'] == p['iterations']
                    and 0 < Fraction(block['min_weight']) <= Fraction(block['max_weight']),
                    'candidate iteration count or weights mismatch')
    return record


def completed_candidate(directory, run_sha256, run):
    directory = Path(directory)
    receipt = json.loads((directory / 'candidate-complete.json').read_text())
    require(receipt['schema_version'] == 1 and receipt['status'] == 'completed_staged_candidate'
            and receipt['run_sha256'] == run_sha256, 'missing or foreign candidate completion receipt')
    return validate_candidate(directory, run_sha256, run,
                              expected_candidate_sha256=receipt['candidate_sha256'],
                              checkpoint_sha256=receipt['checkpoint_sha256'], setup_sha256=receipt['setup_sha256'])
