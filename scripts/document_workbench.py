"""Explicit opt-in private document OCR / translation + localhost preview.

No network except an explicitly authorized OpenAI translate command. Never
commits or uploads originals, translated texts, API keys or budget ledgers.
"""
from __future__ import annotations
import argparse
import functools
import json
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent.document_workbench import (
    OpenAIPageTranslator, prepare_pdf, translate_bundle, read_json, store_tender_binding
)

ROOT=Path("var/tenderscout/document_workbench")
BUDGET=Path("var/tenderscout/document_translation_budget.sqlite3")


def options():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    prep=sub.add_parser("prepare",help="Extract PDF pages; run local Tesseract only when needed")
    prep.add_argument("--file",type=Path,required=True)
    prep.add_argument("--out",type=Path,default=ROOT)
    prep.add_argument("--ocr-langs",default="por+eng")
    prep.add_argument("--max-pages",type=int,default=40)
    prep.add_argument("--force-extract",action="store_true")

    attached=sub.add_parser("prepare-tender",help="Use hash-verified downloaded tender PDFs from local SQLite")
    attached.add_argument("--record-id",required=True)
    attached.add_argument("--db",type=Path,default=Path("var/tenderscout/unified_registry.sqlite3"))
    attached.add_argument("--capture-root",type=Path,default=Path("var/tenderscout/captures"))
    attached.add_argument("--out",type=Path,default=ROOT)
    attached.add_argument("--ocr-langs",default="por+eng")
    attached.add_argument("--max-pages",type=int,default=40)
    attached.add_argument("--max-documents",type=int,default=3)

    trans=sub.add_parser("translate",help="Explicit bounded OpenAI machine translation")
    trans.add_argument("--document",required=True,help="SHA-256 printed by prepare")
    trans.add_argument("--out",type=Path,default=ROOT)
    trans.add_argument("--target",choices=["ru","en"],default="ru")
    trans.add_argument("--budget-db",type=Path,default=BUDGET)
    trans.add_argument("--max-usd",default="1.00")
    trans.add_argument("--max-chunks",type=int,default=12)
    trans.add_argument("--authorize-paid",action="store_true")

    show=sub.add_parser("inspect",help="Read extracted/translated local status without API calls")
    show.add_argument("--document",required=True)
    show.add_argument("--out",type=Path,default=ROOT)
    show.add_argument("--target",choices=["ru","en"],default="ru")

    web=sub.add_parser("serve",help="Localhost-only static document preview")
    web.add_argument("--out",type=Path,default=ROOT)
    web.add_argument("--port",type=int,default=8765)
    return p.parse_args()


def bundle_for(root,digest):
    if not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise ValueError("document_must_be_sha256")
    bundle=Path(root)/digest
    if not bundle.is_dir() or bundle.is_symlink():
        raise ValueError("document_not_prepared")
    return bundle


class LocalOnly(SimpleHTTPRequestHandler):
    def list_directory(self,path):
        self.send_error(403,"directory_listing_disabled")
        return None
    def end_headers(self):
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","SAMEORIGIN")
        self.send_header("Cache-Control","no-store")
        super().end_headers()


def main():
    a=options()
    if a.command=="prepare":
        data,bundle=prepare_pdf(a.file,a.out,ocr_langs=a.ocr_langs,
                                  max_pages=a.max_pages,force=a.force_extract)
        print(json.dumps({"document":data["source_sha256"],"pages_total":data["pages_total"],
                          "pages_processed":data["pages_processed"],
                          "extraction_complete":data["extraction_complete"],
                          "issues":data["issues"],"folder":str(bundle),
                          "original_pdf":str(bundle/"original.pdf"),
                          "ocr_preview_html":str(bundle/"ocr_preview.html")},ensure_ascii=False,indent=2))
        return
    if a.command=="prepare-tender":
        from agent.local_evidence import verified_local_documents
        from integration.unified_registry import UnifiedRegistry
        if not 1<=a.max_documents<=10:
            raise SystemExit("max_documents_budget_invalid")
        with UnifiedRegistry(a.db) as db:
            docs=verified_local_documents(db,a.record_id,a.capture_root)
        results=[]
        for url,path in list(docs.items())[:a.max_documents]:
            # Only original hash-verified local PDFs; never download unapproved links.
            if not path.is_file():
                continue
            with path.open("rb") as f:
                if f.read(4)!=b"%PDF":
                    continue
            data,bundle=prepare_pdf(path,a.out,ocr_langs=a.ocr_langs,max_pages=a.max_pages)
            link=store_tender_binding(bundle,a.record_id,url)
            results.append({"document":data["source_sha256"],"pages_total":data["pages_total"],
                            "extraction_complete":data["extraction_complete"],
                            "issues":data["issues"],"ocr_preview_html":str(bundle/"ocr_preview.html"),"binding":link})
        print(json.dumps({"record_id":a.record_id,"documents_processed":len(results),
                          "documents":results,
                          "no_local_verified_pdf":not bool(results)},ensure_ascii=False,indent=2))
        return
    if a.command=="serve":
        if not a.out.is_dir():
            raise SystemExit("Nothing prepared yet: run prepare first")
        if not 1024<=a.port<=65535:
            raise SystemExit("port_must_be_1024_to_65535")
        handler=functools.partial(LocalOnly,directory=str(a.out.resolve()))
        server=ThreadingHTTPServer(("127.0.0.1",a.port),handler)
        print(f"Local-only document viewer: http://127.0.0.1:{a.port}/<document-sha>/ocr_preview.html (OCR) and translated_ru.html (translation)",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return
    bundle=bundle_for(a.out,a.document)
    if a.command=="inspect":
        data=read_json(bundle/"extracted.json")
        result={"document":a.document,"pages_total":data["pages_total"],
                "extraction_complete":data["extraction_complete"],"issues":data["issues"]}
        t=bundle/f"translated_{a.target}.json"
        if t.is_file():
            old=read_json(t)
            result["translation"]={"status":old["status"],"model":old["model"],
                                    "pages_ready":sum(p["status"]=="translated" for p in old["pages"]),
                                    "warnings":old["quality_warnings"],
                                    "preview_html":str(bundle/f"translated_{a.target}.html")}
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return
    if a.command=="translate":
        # Reject keyless/non-opted invocations BEFORE constructing a budget file.
        if not a.authorize_paid:
            raise SystemExit("Need --authorize-paid for an OpenAI translation")
        translator=OpenAIPageTranslator(a.budget_db,limit=a.max_usd,authorize_paid=True)
        try:
            translated=translate_bundle(bundle,translator,target=a.target,max_chunks=a.max_chunks)
            reserved=translator.budget.db.execute(
                "SELECT COALESCE(SUM(micros),0) FROM paid_reservations").fetchone()[0]/1e6
            print(json.dumps({"document":a.document,"status":translated["status"],
                              "api_calls_this_run":translated["api_calls_this_run"],
                              "cached_chunks_used":translated["cached_chunks_used"],
                              "interrupted_by_error":translated.get("interrupted_by_error"),
                              "quality_warnings":translated["quality_warnings"],
                              "budget_reserved_usd_cumulative":reserved,
                              "preview_html":str(bundle/f"translated_{a.target}.html")},
                              ensure_ascii=False,indent=2))
        finally:
            translator.budget.db.close()


if __name__=="__main__":
    main()
