"""Read transmission projects from a saved copy of EGAT's public plan."""
from lxml import etree, html

from collectors.planning.models import project


def parse(config, body, url):
    try:
        page = html.fromstring(body)
    except etree.ParserError as exc:
        raise ValueError("Expected an HTML copy of EGAT's transmission plan") from exc

    projects = []
    found_plan_table = False
    for table in page.xpath("//table"):
        headers = [" ".join(cell.text_content().split()).casefold()
                   for cell in table.xpath("(.//tr)[1]/th")]
        if headers != ["project", "expected completion"]:
            continue
        found_plan_table = True
        section = " ".join(table.xpath("string(preceding::h3[1])").split())
        status = section or "Transmission plan"
        locator = f"{status}, Project and Expected Completion columns"
        for row in table.xpath(".//tr[td]"):
            cells = [" ".join(cell.text_content().split()) for cell in row.xpath("./td")]
            if len(cells) != 2 or not all(cells):
                continue
            title, completion = cells
            if completion.casefold().startswith("completed"):
                continue
            if any(term in title.casefold() for term in (
                "fire protection", "submarine", "substation improvement"
            )):
                continue
            projects.append(project(
                config, title, url, f"{title} | {completion}",
                buyer="Electricity Generating Authority of Thailand (EGAT)",
                locator=locator, completion=completion, status=status,
            ))
    if not found_plan_table:
        raise ValueError("EGAT's Project and Expected Completion table was not found")
    return projects
