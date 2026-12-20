"""Bounded extraction for legacy and non-PDF attachments. Never execute macros."""
from __future__ import annotations
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from email.message import Message
from pathlib import Path
from urllib.parse import urlsplit


def document_hint(url, mime="", disposition=""):
    headers=Message()
    if disposition:
        headers["Content-Disposition"]=disposition
    filename=headers.get_filename() or urlsplit(url).path
    extension=Path(filename).suffix.lower().lstrip(".")
    return {
        "application/msword":"doc", "application/vnd.ms-excel":"xls", "text/html":"html",
    }.get(mime.split(";",1)[0].lower(),extension)


def document_kind(body: bytes, hint=""):
    if body.startswith(b"%PDF"):return "pdf"
    if body.startswith(b"\x89PNG\r\n\x1a\n"):return "png"
    if body.startswith(b"\xff\xd8\xff"):return "jpg"
    if body.startswith(b"RIFF") and body[8:12]==b"WEBP":return "webp"
    if body.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                names=set(archive.namelist())
                if "word/document.xml" in names:return "docx"
                if "xl/workbook.xml" in names:return "xlsx"
                return "zip"
        except (OSError,ValueError,zipfile.BadZipFile):return "unsupported"
    if body.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return hint if hint in ("doc","xls") else "unsupported"
    if hint in ("html","htm") and re.match(rb"\s*(?:<!doctype html|<html|<head|<body|<div|<p|<table)",body[:300],re.I):
        return "html"
    return "unsupported"


def _legacy_word(path, max_text_chars):
    binary=shutil.which("antiword")
    if not binary:return None,"antiword_not_installed"
    # No shell; launch a tiny isolated wrapper with fixed CPU, address-space
    # and output limits. Antiword reads legacy Word text, not macro programs.
    code=("import os,resource,sys; "
          "resource.setrlimit(resource.RLIMIT_CPU,(10,10)); "
          "resource.setrlimit(resource.RLIMIT_AS,(536870912,536870912)); "
          "resource.setrlimit(resource.RLIMIT_FSIZE,(4194304,4194304)); "
          "os.execv(sys.argv[1],[sys.argv[1],'-m','UTF-8.txt',sys.argv[2]])")
    try:
        with tempfile.TemporaryDirectory() as folder:
            with tempfile.TemporaryFile() as output:
                result=subprocess.run([sys.executable,"-I","-c",code,binary,str(path.resolve())],
                    cwd=folder,stdout=output,stderr=subprocess.DEVNULL,timeout=15,check=False,
                    env={"PATH":os.defpath,"LANG":"C.UTF-8","HOME":folder})
                if result.returncode:return None,"legacy_doc_parse_failed"
                output.seek(0)
                text=output.read(max_text_chars*4+1).decode("utf-8",errors="replace")
                return text[:max_text_chars], "text_budget" if len(text)>max_text_chars else None
    except subprocess.TimeoutExpired:return None,"legacy_doc_timeout"
    except (OSError,ValueError):return None,"legacy_doc_unavailable"


def extract_other(path, kind, *, max_text_chars=200000, max_rows=10000,max_columns=256,max_cells=100000):
    """Return the same part contract as the core extractor, with honest locators."""
    path=Path(path);body=path.read_bytes();parts=[];issues=[]
    if len(body)>20_000_000:return {"parts":[],"issues":[{"reason":"byte_budget"}],"complete":False}
    def add(text,locator,fmt,**kw):
        if len(text)>max_text_chars:issues.append({"locator":locator,"reason":"text_budget"})
        parts.append({"text":text[:max_text_chars],"locator":locator,"format":fmt,
                      "sha256":hashlib.sha256(body).hexdigest(),"pages":None,"needs_ocr":False,**kw})
    try:
        if kind=="html":
            from lxml import html,etree
            node=html.fromstring(body,parser=html.HTMLParser(no_network=True))
            for item in node.xpath("//script|//style|//noscript|//iframe|//object|//form"):
                if item.getparent() is not None:item.getparent().remove(item)
            add(" ".join(node.text_content().split()),"HTML visible text","html")
        elif kind=="doc":
            text,reason=_legacy_word(path,max_text_chars)
            if reason:issues.append({"reason":reason})
            if text:add(text,"Legacy DOC extracted text (page numbers unavailable)","doc")
        elif kind=="xls":
            import xlrd
            book=xlrd.open_workbook(file_contents=body,on_demand=True)
            cells=0;chars=0;stopped=False
            try:
                for i in range(book.nsheets):
                    sheet=book.sheet_by_index(i);lines=[]
                    if sheet.nrows>max_rows or sheet.ncols>max_columns:issues.append({"reason":"worksheet_dimension_budget","locator":sheet.name})
                    for row in range(min(sheet.nrows,max_rows)):
                        for col in range(min(sheet.ncols,max_columns)):
                            value=sheet.cell_value(row,col)
                            if value=="":continue
                            cells+=1;line=f"R{row+1}C{col+1}: {value}"
                            chars+=len(line)
                            if cells>max_cells or chars>max_text_chars:
                                issues.append({"reason":"worksheet_cell_or_text_budget"});stopped=True;break
                            lines.append(line)
                        if stopped:break
                    add("\n".join(lines),"XLS worksheet: "+sheet.name,"xls",formulas_evaluated=False)
                    if stopped:break
            finally:book.release_resources()
        else:
            issues.append({"reason":"unsupported_document_format"})
    except Exception as exc:
        # Fixed type only; never raw parser exception or file path.
        issues.append({"reason":"document_parse_failed","error_type":type(exc).__name__})
    if not any(p["text"].strip() for p in parts):issues.append({"reason":"no_readable_text"})
    return {"parts":parts,"issues":issues,"complete":bool(parts) and not issues}
