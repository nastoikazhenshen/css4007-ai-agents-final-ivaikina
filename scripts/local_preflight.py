"""Read-only local environment check for PyCharm or terminal; no API calls.

Optional --init creates private persistent folders, but never writes credentials
or executes online collections / models.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

PROJECT=Path(__file__).resolve().parents[1]
PACKAGES=('httpx','jsonschema','pydantic','pytest','lxml','fitz')
OCR_LANGUAGES={'eng','ind','por','spa','tha','tur'}


def preflight(db, capture_root, backup_dir, *, initialize=False):
    db=Path(db).expanduser().resolve()
    capture_root=Path(capture_root).expanduser().resolve()
    backup_dir=Path(backup_dir).expanduser().resolve()
    if initialize:
        db.parent.mkdir(parents=True,exist_ok=True)
        capture_root.mkdir(parents=True,exist_ok=True)
        backup_dir.mkdir(parents=True,exist_ok=True)
    packages={name:importlib.util.find_spec(name) is not None for name in PACKAGES}
    try:
        listed=subprocess.run(['tesseract','--list-langs'],capture_output=True,text=True,timeout=5,check=True)
        ocr_languages=set(listed.stdout.splitlines()) & OCR_LANGUAGES
    except (OSError,subprocess.SubprocessError):
        ocr_languages=set()
    present=db.exists()
    result={
        'python_version':'.'.join(map(str,sys.version_info[:3])),
        'python_312_or_newer':sys.version_info>=(3,12),
        'project_root':str(PROJECT),
        'database':str(db),
        'database_exists':present,
        'sqlite_integrity':'not_created',
        'canonical_leads':None,
        'stored_source_runs':None,
        'capture_directory':str(capture_root),
        'capture_directory_exists':capture_root.is_dir(),
        'backup_directory':str(backup_dir),
        'backup_directory_exists':backup_dir.is_dir(),
        'required_packages':packages,
        'ocr_languages_installed':sorted(ocr_languages),
        'ocr_languages_missing':sorted(OCR_LANGUAGES-ocr_languages),
        'environment_ready':False,
        'network_requests_made':0,
        'model_requests_made':0,
    }
    if present:
        if not db.is_file():raise ValueError('SQLite path exists but is not a file')
        con=sqlite3.connect(f'file:{db}?mode=ro',uri=True)
        try:
            result['sqlite_integrity']=con.execute('PRAGMA integrity_check').fetchone()[0]
            tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'leads' in tables:
                result['canonical_leads']=con.execute('SELECT COUNT(*) FROM leads').fetchone()[0]
            if 'source_runs' in tables:
                result['stored_source_runs']=con.execute('SELECT COUNT(*) FROM source_runs').fetchone()[0]
        finally:con.close()
    result['environment_ready']=(result['python_312_or_newer'] and all(packages.values())
        and capture_root.is_dir() and backup_dir.is_dir()
        and result['sqlite_integrity'] in ('not_created','ok'))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',default=str(PROJECT/'var/tenderscout/unified_registry.sqlite3'))
    p.add_argument('--capture-root',default=str(PROJECT/'var/tenderscout/captures'))
    p.add_argument('--backup-dir',default=str(PROJECT/'var/tenderscout/backups'))
    p.add_argument('--init',action='store_true',help='Create persistent local folders; no network or secrets')
    args=p.parse_args()
    data=preflight(args.db,args.capture_root,args.backup_dir,initialize=args.init)
    print(json.dumps(data,ensure_ascii=False,indent=2))
    if not data['environment_ready']:raise SystemExit(2)


if __name__=='__main__':main()
