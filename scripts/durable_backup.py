"""Validated offline backups of the persistent tender registry and source captures.

Archives are private and MAY contain original procurement documents, emails and
raw API responses. Do not commit or publish them, or include API secrets.
Runner-local backups are ephemeral unless explicitly downloaded to durable storage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import tempfile
from datetime import datetime, timezone
import zipfile

SQLITE_SUFFIXES={'.sqlite','.sqlite3','.db'}
SOURCE_SUFFIXES=SQLITE_SUFFIXES|{'.json','.jsonl','.csv','.pdf','.png','.jpg','.jpeg','.webp','.gz'}
MAX_BYTES=1_000_000_000
MAX_FILES=20_000
BLOCK=1024*1024
BANNED_PARTS={'secrets','.git','.env','.venv','__pycache__','credentials','private_keys'}
BANNED_TOKENS=('api_key','service_account','credentials','paid_budget','private_key','token_secret')


def sha256_file(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda:handle.read(BLOCK),b''):h.update(chunk)
    return h.hexdigest()


def permitted_capture(path):
    parts=path.parts
    if any(x.startswith('.') or x.lower() in BANNED_PARTS for x in parts):return False
    if any(token in x.lower() for x in parts for token in BANNED_TOKENS):return False
    return path.suffix.lower() in SOURCE_SUFFIXES


def check_db(path):
    con=sqlite3.connect(f'file:{Path(path).resolve()}?mode=ro',uri=True)
    try:
        result=con.execute('PRAGMA quick_check').fetchone()
        if not result or result[0]!='ok':raise ValueError('SQLite integrity check failed')
        return {str(row[0]):int(row[1]) for row in con.execute(
            "SELECT name, (SELECT COUNT(*) FROM sqlite_master) FROM sqlite_master WHERE type='table' ORDER BY name")}
    finally:con.close()


def consistent_sqlite_copy(source,dest):
    source=Path(source);dest=Path(dest)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(f'file:{source.resolve()}?mode=ro',uri=True) as reader:
        with sqlite3.connect(dest) as writer:reader.backup(writer)
    check_db(dest)


def make_backup(registry,captures,archive,*,include_documents=True,
                max_bytes=MAX_BYTES,max_files=MAX_FILES):
    registry=Path(registry);captures=Path(captures);archive=Path(archive)
    if not registry.is_file() or registry.is_symlink():raise ValueError('Registry file missing or unsafe')
    if not captures.is_dir() or captures.is_symlink():raise ValueError('Source capture directory missing or unsafe')
    if archive.exists():raise FileExistsError('Backup already exists; refusing overwrite')
    if not 0<max_bytes<=5_000_000_000 or max_files<1:raise ValueError('Invalid backup size budget')
    archive.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='tenderscout-backup-') as temp:
        stage=Path(temp);captured=[];size=0
        def add(src,name,sqlite=False):
            nonlocal size
            if len(captured)>=max_files:raise ValueError('Too many backup files')
            dest=stage/name;dest.parent.mkdir(parents=True,exist_ok=True)
            if sqlite:consistent_sqlite_copy(src,dest)
            else:
                # Never follow symlinks, even if a previous process placed one in captures.
                if src.is_symlink():raise ValueError('Symlink in capture set')
                with src.open('rb') as inp,dest.open('wb') as out:
                    while chunk:=inp.read(BLOCK):
                        size+=len(chunk)
                        if size>max_bytes:raise ValueError('Backup size budget exceeded')
                        out.write(chunk)
            size+=dest.stat().st_size if sqlite else 0
            if size>max_bytes:raise ValueError('Backup size budget exceeded')
            captured.append({'path':name.as_posix(),'bytes':dest.stat().st_size,
                             'sha256':sha256_file(dest),'sqlite':sqlite})
        add(registry,PurePosixPath('registry.sqlite3'),sqlite=True)
        for src in sorted(captures.rglob('*')):
            if not src.is_file() or src.is_symlink():continue
            rel=src.relative_to(captures)
            if not permitted_capture(rel):continue
            if not include_documents and any(x in {'documents','attachments'} for x in rel.parts):continue
            add(src,PurePosixPath('captures')/PurePosixPath(rel.as_posix()),
                sqlite=src.suffix.lower() in SQLITE_SUFFIXES)
        manifest={'schema':'tenderscout.backup.v1',
                  'created_at':datetime.now(timezone.utc).isoformat(),
                  'registry':'registry.sqlite3','capture_prefix':'captures/',
                  'source_count':sum(x['sqlite'] for x in captured)-1,
                  'file_count':len(captured),'total_uncompressed_bytes':size,
                  'files':captured,
                  'warning':'Private original API captures; never publish or commit. Restore does not validate tender Active status.'}
        part=archive.with_name(archive.name+'.partial')
        try:
            with zipfile.ZipFile(part,'w',compression=zipfile.ZIP_DEFLATED,
                                 compresslevel=6,allowZip64=True) as out:
                out.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,
                                   sort_keys=True,indent=2)+'\n')
                for entry in captured:
                    out.write(stage/entry['path'],entry['path'])
            os.chmod(part,0o600)
            part.replace(archive)
        finally:
            if part.exists():part.unlink()
    return verify_backup(archive)


def verify_backup(path,*,max_bytes=MAX_BYTES):
    path=Path(path)
    with zipfile.ZipFile(path,'r') as zipf:
        files=zipf.namelist()
        if files.count('manifest.json')!=1 or len(files)!=len(set(files)):
            raise ValueError('Missing manifest or duplicate paths')
        manifest=json.loads(zipf.read('manifest.json'))
        if manifest.get('schema')!='tenderscout.backup.v1':raise ValueError('Unsupported backup schema')
        listed=manifest.get('files')
        if not isinstance(listed,list) or not 1<=len(listed)<=MAX_FILES:raise ValueError('Invalid backup file count')
        if len(files)!=len(listed)+1 or len(listed)!=manifest.get('file_count'):
            raise ValueError('Unlisted or missing backup files')
        if sum(int(x.get('bytes',-1)) for x in listed)>max_bytes:raise ValueError('Archive size budget exceeded')
        for entry in listed:
            name=entry['path'];p=PurePosixPath(name)
            if p.is_absolute() or '..' in p.parts or name not in files or not (name=='registry.sqlite3' or name.startswith('captures/')):
                raise ValueError('Unsafe backup member')
            info=zipf.getinfo(name)
            if (info.external_attr>>16)&0o170000 == 0o120000:raise ValueError('Symlink member rejected')
            if info.file_size!=entry['bytes']:raise ValueError('Archive member size mismatch')
            h=hashlib.sha256()
            with zipf.open(name) as obj:
                for block in iter(lambda:obj.read(BLOCK),b''):h.update(block)
            if h.hexdigest()!=entry['sha256']:raise ValueError('Backup checksum mismatch')
        if 'registry.sqlite3' not in {x['path'] for x in listed}:raise ValueError('Registry absent')
    return manifest


def restore_backup(archive,destination):
    """All-or-nothing restore into a NEW directory. Never clobber a live registry."""
    destination=Path(destination)
    if destination.exists():raise FileExistsError('Restore destination must not exist')
    manifest=verify_backup(archive)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.tenderscout-restore-',dir=destination.parent) as tmp:
        staging=Path(tmp)/'restored';staging.mkdir()
        with zipfile.ZipFile(archive) as zipf:
            for entry in manifest['files']:
                name=entry['path'];target=staging/name
                target.parent.mkdir(parents=True,exist_ok=True)
                with zipf.open(name) as inp,target.open('wb') as out:
                    while chunk:=inp.read(BLOCK):out.write(chunk)
                if sha256_file(target)!=entry['sha256']:raise ValueError('Restore checksum mismatch')
                if entry['sqlite']:check_db(target)
        if destination.exists():raise FileExistsError('Destination created concurrently')
        staging.rename(destination)
    return {'restored_to':str(destination),'file_count':manifest['file_count'],
            'registry':str(destination/'registry.sqlite3'),
            'captures':str(destination/'captures'),
            'sqlite_integrity':'ok'}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    actions=ap.add_subparsers(dest='command',required=True)
    b=actions.add_parser('backup')
    b.add_argument('--registry',required=True)
    b.add_argument('--captures',required=True)
    b.add_argument('--output',required=True)
    b.add_argument('--without-documents',action='store_true')
    v=actions.add_parser('verify')
    v.add_argument('--archive',required=True)
    r=actions.add_parser('restore')
    r.add_argument('--archive',required=True)
    r.add_argument('--destination',required=True)
    args=ap.parse_args()
    if args.command=='backup':
        result=make_backup(args.registry,args.captures,args.output,
                           include_documents=not args.without_documents)
    elif args.command=='verify':result=verify_backup(args.archive)
    else:result=restore_backup(args.archive,args.destination)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
