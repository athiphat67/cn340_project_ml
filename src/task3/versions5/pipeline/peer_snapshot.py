"""Trusted partitioning and bounded reads of the new M2 peer inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import yaml


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str,
                               allow_nan=False) + '\n', encoding='utf-8')


def discover(config: dict) -> dict[str, dict[str, Path]]:
    found: dict[str, dict[str, Path]] = {}
    for root in config['source_roots']:
        for interval, tag in (('1m', '1M'), ('5m', '5M')):
            for path in sorted((Path(root) / interval).glob(f'*_{tag}_*.parquet')):
                symbol = path.name.split(f'_{tag}_')[0]
                if symbol in config['excluded_targets']:
                    continue
                pair = found.setdefault(symbol, {})
                if interval in pair:
                    raise ValueError(f'Duplicate release for {symbol}/{interval}')
                pair[interval] = path
    if not found or any(set(pair) != {'1m', '5m'} for pair in found.values()):
        raise ValueError('Every peer needs one declared 1m/5m pair')
    return dict(sorted(found.items()))


def read_development(path: Path, *, start: date, end: date,
                     boundary: date, columns=None) -> pa.Table:
    """Reject mixed row groups BEFORE decoding; push explicit dates into the reader."""
    resolved = path.resolve()
    if 'development' not in resolved.parts or any(p.lower() == 'sealed' for p in resolved.parts):
        raise ValueError('Reader requires a physical development path')
    if not start <= end <= boundary:
        raise ValueError('Invalid development date bounds')
    pf = pq.ParquetFile(path)
    index = pf.schema_arrow.names.index('trade_date')
    for group in range(pf.metadata.num_row_groups):
        stats = pf.metadata.row_group(group).column(index).statistics
        if not stats or not stats.has_min_max or stats.max > boundary:
            raise ValueError('Unsafe development row group; rebuild the physical snapshot')
    return pq.read_table(path, columns=columns,
                         filters=[('trade_date', '>=', start), ('trade_date', '<=', end)])


def build(config_path: Path) -> dict:
    config = yaml.safe_load(config_path.read_text())
    base = yaml.safe_load(Path(config['base_config']).read_text())
    root = Path(config['snapshot_root'])
    if root.exists():
        raise FileExistsError(root)
    sources = discover(config)
    start, end, seal_start, seal_end = (date.fromisoformat(config[k]) for k in
                                       ('snapshot_start', 'development_end', 'sealed_start', 'sealed_end'))
    if (seal_start - end).days != 1 or not start <= end < seal_start <= seal_end:
        raise ValueError('Invalid partition boundaries')
    # Trusted date-only attestation: no label/price field is read from final-test rows.
    official_path = Path(base['data']['official_daily']['path'])
    if sha256(official_path) != base['data']['official_daily']['sha256']:
        raise ValueError('Official calendar source digest changed')
    official = pq.read_table(official_path, columns=['trade_date'])['trade_date']
    required_final_dates = {d for d in official.to_pylist() if seal_start <= d <= seal_end}
    if not required_final_dates:
        raise ValueError('Empty attested calendar')
    root.mkdir(parents=True)
    manifest = {'status': 'BUILDING', 'created_at': datetime.now(timezone.utc).isoformat(),
                'config_sha256': sha256(config_path), 'development_start': str(start),
                'development_end': str(end), 'sealed_start': str(seal_start),
                'sealed_end': str(seal_end), 'sources': {},
                'trusted_builder_exception': 'Decode only to partition immutable inputs; '
                'no sealed price statistics. Date-only coverage attestation, not quality approval.'}
    try:
        for symbol, pair in sources.items():
            for interval, path in pair.items():
                before = sha256(path)
                table = pq.read_table(path)
                dates = table['trade_date']
                dev = table.filter(pc.and_(pc.greater_equal(dates, pa.scalar(start)),
                                           pc.less_equal(dates, pa.scalar(end))))
                sealed = table.filter(pc.and_(pc.greater_equal(dates, pa.scalar(seal_start)),
                                              pc.less_equal(dates, pa.scalar(seal_end))))
                record = {'source_path': str(path), 'source_sha256': before,
                          'schema': str(table.schema), 'source_rows': table.num_rows,
                          'development_rows': dev.num_rows,
                          'final_dates_complete': required_final_dates.issubset(
                              set(sealed['trade_date'].to_pylist()))}
                for partition, part in (('development', dev), ('sealed', sealed)):
                    output = root / partition / f'{symbol}_{interval}.parquet'
                    output.parent.mkdir(parents=True, exist_ok=True)
                    pq.write_table(part, output, compression='zstd', row_group_size=100_000)
                    record[f'{partition}_sha256'] = sha256(output)
                    if not pq.read_table(output).equals(part):
                        raise ValueError(f'Partition roundtrip changed {symbol}/{interval}')
                if sha256(path) != before:
                    raise ValueError(f'Input changed during build: {symbol}/{interval}')
                record['source_unchanged'] = True
                manifest['sources'][f'{symbol}_{interval}'] = record
                print(f'Partitioned {symbol}/{interval}', flush=True)
        manifest['status'] = 'PASS'
    except Exception as exc:
        manifest['status'] = 'FAIL'
        manifest['error_type'] = type(exc).__name__
        raise
    finally:
        write_json(root / 'snapshot_manifest.json', manifest)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    build(parser.parse_args().config)
