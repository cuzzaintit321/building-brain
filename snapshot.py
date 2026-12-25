"""Stream an online SQLite backup or restore it to a new, private directory."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

DB_NAME = 'buildingbrain.db'
DEFAULT = Path(os.getenv('DATA_DIR', 'data')) / DB_NAME
ATTACHMENTS = "SELECT filename FROM documents UNION SELECT filename FROM notes WHERE filename != ''"
MAX_MANIFEST_BYTES = 10 * 1024 * 1024


def inspect_db(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('Database integrity check failed')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Missing referenced record')
        names = set()
        for (name,) in db.execute(ATTACHMENTS):
            if not name or Path(name).name != name or name in ('.', '..') or '\\' in name or '/' in name:
                raise ValueError('Unexpected attachment path')
            names.add('uploads/' + name)
        return names


def digest(stream):
    result = hashlib.sha256()
    while chunk := stream.read(1024 * 1024):
        result.update(chunk)
    return result.hexdigest()


def backup(source, output):
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / DB_NAME
        with (
            closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as live,
            closing(sqlite3.connect(snapshot)) as dest,
        ):
            live.backup(dest)
            dest.execute('PRAGMA journal_mode=DELETE')
        files = inspect_db(snapshot)
        manifest = {}
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name in [DB_NAME, *sorted(files)]:
                path = snapshot if name == DB_NAME else source.parent / name
                if path.is_symlink() or not path.is_file() or path.parent.is_symlink():
                    raise ValueError('Missing or unsafe backup entry: ' + name)
                checksum = hashlib.sha256()
                with path.open('rb') as src, archive.open(name, 'w', force_zip64=True) as dst:
                    while chunk := src.read(1024 * 1024):
                        checksum.update(chunk)
                        dst.write(chunk)
                manifest[name] = checksum.hexdigest()
            archive.writestr('manifest.json', json.dumps(manifest, sort_keys=True))


def _safe_archive_target(root: Path, entry_name: str) -> Path:
    if (
        not entry_name
        or entry_name.startswith(('/', '\\'))
        or '\\' in entry_name
        or '..' in entry_name.split('/')
    ):
        raise ValueError('Unsafe archive path: ' + entry_name)
    resolved_root = root.resolve()
    resolved_path = (resolved_root / entry_name).resolve()
    if not resolved_path.is_relative_to(resolved_root) or resolved_path == resolved_root:
        raise ValueError('Path escapes target directory: ' + entry_name)
    return resolved_path


def restore(source, target):
    target.mkdir(mode=0o700, exist_ok=False)
    try:
        with zipfile.ZipFile(source) as archive:
            for info in archive.infolist():
                _safe_archive_target(target, info.filename)
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError('Symlinks are not permitted in backup archives')
            manifest_info = archive.getinfo('manifest.json')
            if manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise ValueError('Manifest exceeds size limit')
            with archive.open(manifest_info) as mf:
                manifest_raw = mf.read(MAX_MANIFEST_BYTES + 1)
            if len(manifest_raw) > MAX_MANIFEST_BYTES:
                raise ValueError('Manifest exceeds size limit')
            manifest = json.loads(manifest_raw)
            if not isinstance(manifest, dict) or not all(
                isinstance(k, str) and isinstance(v, str) and re.fullmatch(r'[0-9a-f]{64}', v)
                for k, v in manifest.items()
            ):
                raise ValueError('Invalid backup manifest')
            if len(archive.namelist()) != len(manifest) + 1:
                raise ValueError('Unexpected archive entries')

            def copy(name):
                path = _safe_archive_target(target, name)
                with archive.open(name) as src, path.open('xb') as dst:
                    shutil.copyfileobj(src, dst)
                with path.open('rb') as f:
                    if digest(f) != manifest[name]:
                        raise ValueError('Checksum mismatch: ' + name)

            copy(DB_NAME)
            names = inspect_db(target / DB_NAME)
            if set(manifest) != names | {DB_NAME}:
                raise ValueError('Incomplete backup')
            # Never revive outstanding invitations or sessions after a rollback.
            with closing(sqlite3.connect(target / DB_NAME)) as restored:
                tables = {r[0] for r in restored.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                with restored:
                    if 'sessions' in tables:
                        restored.execute('DELETE FROM sessions')
                    if 'workforce_shifts' in tables:
                        restored.execute('DELETE FROM workforce_shifts')
                    if 'workforce_history' in tables:
                        restored.execute('DELETE FROM workforce_history')
                    if 'members' in tables:
                        restored.execute('UPDATE members SET invitation=NULL,expires=0 WHERE hash IS NULL')
            (target / 'uploads').mkdir(mode=0o700)
            for name in names:
                copy(name)
    except BaseException:
        shutil.rmtree(target)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('backup').add_argument('--database', type=Path, default=DEFAULT)
    recovery = commands.add_parser('restore')
    recovery.add_argument('archive', type=Path)
    recovery.add_argument('destination', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == 'backup':
        if sys.stdout.isatty():
            parser.error('Redirect standard output to a new backup file')
        backup(args.database, sys.stdout.buffer)
    else:
        restore(args.archive, args.destination)
