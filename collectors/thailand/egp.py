"""Official Thai e-GP RSS invitations, scoped to the national and provincial utilities."""
from datetime import date, datetime, timedelta
import re
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

from lxml import etree

from collectors.common.pagination import Page
from collectors.common.records import notice
from collectors.common.runtime import SourceError, allowed


FEED = "https://process.gprocurement.go.th/EPROCRssFeedWeb/egpannouncerss.xml"
BUYERS = {
    "S506": "Provincial Electricity Authority (PEA)",
    "S504": "Electricity Generating Authority of Thailand (EGAT)",
}


def publication_day():
    return datetime.now(ZoneInfo("Asia/Bangkok")).date()


def partitions(options):
    start = date.fromisoformat(options["start"])
    end = date.fromisoformat(options["end"])
    for buyer in BUYERS:
        yield buyer, None, start.isoformat(), end.isoformat()
    for offset in range((end - start).days + 1):
        day = (end - timedelta(days=offset)).isoformat()
        for buyer in BUYERS:
            yield buyer, day, start.isoformat(), end.isoformat()


def listing(options, partition):
    buyer, day, _, _ = partition
    query = {"deptId": buyer, "anounceType": "D0"}
    if day:
        query["announceDate"] = day.replace("-", "")
    return f"{FEED}?{urlencode(query)}"


def loader(fetch, url):
    response = fetch.get(url)
    # The feed declares Windows-874. Parse bytes so Thai text is decoded from
    # the XML declaration even when the HTTP response omits its charset.
    return response.content


def page(body, url):
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    try:
        root = etree.fromstring(body, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise SourceError("Expected an e-GP RSS XML response", "parse_error") from exc
    channel = root.find("channel")
    if root.tag != "rss" or channel is None or channel.find("lastBuildDate") is None:
        raise SourceError("Expected verified e-GP RSS channel fields", "parse_error")
    buyer = parse_qs(urlsplit(url).query)["deptId"][0]
    rows = []
    for item in channel.findall("item"):
        description = (item.findtext("description") or "").strip()
        identifier = description.split(",", 1)[0].strip()
        title = (item.findtext("title") or "").strip()
        published = (item.findtext("pubDate") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not re.fullmatch(r"\d{11}", identifier) or not title or not published:
            raise SourceError("e-GP invitation is missing its project number, title or date", "parse_error")
        rows.append({
            "_source_key": f"{identifier}:{link}",
            "id": identifier,
            "title": title,
            "description": description,
            "published": published,
            "link": link,
            "buyer": buyer,
        })
    return Page(list({row["_source_key"]: row for row in rows}.values()), None)


def in_publication_window(row, partition):
    _, _, start, end = partition
    published = date.fromisoformat(row["published"]).isoformat()
    return start <= published <= end


def parse(config, row, observed):
    link = row["link"]
    documents = []
    if allowed(link, config["approved_hosts"]):
        documents.append({
            "title": "Official Thai e-GP invitation",
            "kind": "tender_notice",
            "url": link,
            "access": "unknown",
        })
    return notice(
        config,
        id=row["id"],
        title=row["title"],
        buyer=BUYERS[row["buyer"]],
        url=documents[0]["url"] if documents else None,
        raw=row,
        description=row["description"],
        published=row["published"],
        status="Invitation published in Thai e-GP; current status requires review",
        documents=documents,
        now=observed,
        locator=f"Thai e-GP RSS invitation {row['id']}",
    )
