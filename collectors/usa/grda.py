"""Public procurement notices published by Grand River Dam Authority."""
from datetime import datetime, timezone
import re
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

from lxml import html

from collectors.common.pagination import Page
from collectors.common.records import notice
from collectors.common.runtime import SourceError, utc


ARCHIVE = "https://grda.com/bids/"
MONTH = r"January|February|March|April|May|June|July|August|September|October|November|December"
BID_CLOSING = re.compile(
    rf"\bBid Submission Deadline is ((?:{MONTH})\s+\d{{1,2}},\s+\d{{4}}),?\s+at\s+"
    r"(\d{1,2}:\d{2})\s*(am|pm)\s+Central Time\b",
    re.IGNORECASE,
)
CENTRAL = ZoneInfo("America/Chicago")


def listing(options, partition):
    return ARCHIVE


def loader(fetch, url):
    ok, reason = fetch.public_file_allowed(url)
    if not ok:
        raise SourceError(reason, "auth_required")
    return fetch.get(url).content


def page(body, url):
    tree = html.fromstring(body)
    main = tree.xpath("(self::main | .//main)[1]")
    if not main or "Archives: Bids" not in " ".join(main[0].xpath("string(.//h1)").split()):
        raise SourceError("Expected GRDA's public Bids archive", "parse_error")
    rows = []
    for article in main[0].xpath(".//article"):
        links = article.xpath("./h2/a[@href]")
        if not links:
            continue
        link = links[0]
        detail_url = urljoin(url, link.get("href"))
        target = urlsplit(detail_url)
        if target.hostname != "grda.com" or not target.path.startswith("/bids/"):
            continue
        rows.append({
            "id": target.path,
            "url": detail_url,
            "title": " ".join(link.text_content().split()),
            "excerpt": " ".join(article.text_content().split()),
        })
    next_pages = tree.xpath('//link[@rel="next"]/@href')
    return Page(rows, urljoin(url, next_pages[0]) if next_pages else None)


def parse(config, row, observed):
    return notice(
        config, id=row["id"], title=row["title"], buyer="Grand River Dam Authority",
        url=row["url"], description=row["excerpt"], raw=row,
        status="Bid opportunity published; amendments require review",
        now=observed, locator="GRDA public bid archive",
    )


def enrich(fetch, record):
    from agent.official_research import official_documents

    url = record["tender_url"]
    body = loader(fetch, url)
    tree = html.fromstring(body)
    candidates = tree.xpath("(self::main | .//main)[1]")
    if not candidates or " ".join(candidates[0].xpath("string(.//h1)").split()) != record["title_original"]:
        raise SourceError("GRDA notice title does not match the archive", "parse_error")
    main = candidates[0]
    record['documents'] = official_documents(body,url,'us_grda')
    published = main.xpath('string(.//*[contains(concat(" ", normalize-space(@class), " "), " the-date ")][1])')
    try:
        record["published_on"] = datetime.strptime(published.strip(), "%b %d, %Y").date().isoformat()
    except ValueError:
        pass
    paragraphs = [" ".join(p.text_content().split()) for p in main.xpath(".//p") if not p.xpath("ancestor::aside")]
    deadlines = {m.group(0): m.groups() for p in paragraphs for m in BID_CLOSING.finditer(p)}
    if len(deadlines) != 1:
        return
    quote, (day, clock, meridiem) = next(iter(deadlines.items()))
    try:
        local = datetime.strptime(f"{day} {clock} {meridiem}", "%B %d, %Y %I:%M %p")
    except ValueError:
        return
    deadline = local.replace(tzinfo=CENTRAL)
    record["deadline_text"] = deadline.isoformat()
    payload = record["raw_payload"]
    payload.update(bid_deadline_at_utc=deadline.astimezone(timezone.utc).isoformat(), deadline_timezone=CENTRAL.key)
    payload["evidence"].append({
        "source_url": url,
        "locator": "GRDA official notice / Bid Submission Deadline",
        "original_excerpt": quote,
        "observed_at": utc(),
    })
