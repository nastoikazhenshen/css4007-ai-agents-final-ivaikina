"""Private staging and reading for tender documents uploaded by the operator."""
import os
import re
import tempfile
from pathlib import Path

from agent.document_workbench import atomic_json, bundle_original, read_json, sha, tender_bundle_refs
from collectors.common.document_formats import document_kind

MAX_BYTES = 20_000_000
MAX_UPLOAD_FILES = 6
FORMATS = {"pdf", "doc", "docx", "xls", "xlsx", "zip", "png", "jpg", "webp"}


def _staging(path, record_id, digest):
    if not re.fullmatch(r"(?:tender_[0-9a-f]{24}|plan_[A-Za-z0-9_:-]{1,160})", record_id or "") or not re.fullmatch(r"[0-9a-f]{64}", digest or ""):
        raise ValueError("invalid_document_binding")
    return Path(path) / ".uploads" / record_id / digest


def _upload_metadata(filename, body):
    if not body or len(body) > MAX_BYTES:
        raise ValueError("invalid_upload_size")
    filename = re.sub(r"[\x00-\x1f\x7f]", "", filename.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    kind = document_kind(body, Path(filename).suffix.lower().lstrip("."))
    if kind not in FORMATS:
        raise ValueError("unsupported_document_format")
    return filename, kind


def _stage(root, record_id, filename, body, kind):
    digest = sha(body)
    folder = _staging(root, record_id, digest)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    original = folder / ("original." + kind)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        tmp.write(body)
    os.replace(tmp.name, original)
    atomic_json(folder / "upload.json", {"filename": filename[:255] or original.name, "format": kind})
    return digest


def stage_upload(root, record_id, filename, body):
    filename,kind=_upload_metadata(filename,body)
    return _stage(root,record_id,filename,body,kind)


def stage_upload_batch(root, record_id, files):
    if not 1 <= len(files) <= MAX_UPLOAD_FILES:
        raise ValueError('invalid_upload_count')
    # Validate the whole selection before writing any staged originals.
    verified=[(_upload_metadata(filename,body),body) for filename,body in files]
    return list(dict.fromkeys(_stage(root,record_id,filename,body,kind) for (filename,kind),body in verified))


def staged_upload(root, record_id, digest):
    folder = _staging(root, record_id, digest)
    info = read_json(folder / "upload.json")
    if info["format"] not in FORMATS:
        raise ValueError("unsupported_document_format")
    original = folder / ("original." + info["format"])
    if original.is_symlink() or original.stat().st_size > MAX_BYTES or sha(original.read_bytes()) != digest:
        raise ValueError("invalid_document_hash")
    return original, info["filename"]


def uploaded_analysis_documents(root, record_id, *, limit=6, include_official=False, priority_digest=None, priority_digests=()):
    """Uploaded texts can inform technical notes only."""
    documents = []
    refs=tender_bundle_refs(root,record_id)
    priorities={*priority_digests,priority_digest}
    if priority_digest or priority_digests:
        refs=sorted(refs,key=lambda pair:pair[0].name not in priorities)
    for bundle, reference in refs:
        official=reference.get("document_url")
        if (official and not include_official) or (not official and not reference.get("uploaded_filename")):
            continue
        try:
            bundle_original(bundle)
            info = read_json(bundle / "extracted.json")
            if info.get("source_sha256") == bundle.name:
                documents.append({**info, "url": official, "manual_upload": not bool(official)})
        except (OSError, ValueError):
            continue
        if len(documents) >= limit:
            break
    return documents


def documents_bound_to_tender(root,record_id,documents):
    """Accept the original document identity and exact link bound to this card."""
    scoped=[]
    for doc in documents:
        digest=doc.get('source_sha256') or ''
        if not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest):
            continue
        bundle=Path(root)/digest
        refs=bundle/'source_refs.json'
        if bundle.is_symlink() or refs.is_symlink():
            continue
        try:
            manifest=read_json(refs)
            if manifest.get('source_sha256')!=digest:
                continue
            links=manifest.get('links',[])
        except (OSError,ValueError,AttributeError):
            continue
        if not isinstance(links,list):
            continue
        for link in links:
            if not isinstance(link,dict) or link.get('record_id')!=record_id:
                continue
            if doc.get('manual_upload'):
                if link.get('link_type')!='manual_upload' or doc.get('url'):
                    continue
            elif (link.get('link_type')!='verified_original_cached_file_only'
                  or not doc.get('url') or link.get('document_url')!=doc['url']):
                continue
            scoped.append(doc)
            break
    return scoped
