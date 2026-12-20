"""Bounded read-only rendering of an already linked official page."""
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import time
from agent.official_research import ResearchBlocked

def render_official_page(reader,url,*,timeout_ms=7000):
    if not reader.policy.permitted(url):raise ResearchBlocked('source_not_permitted')
    host=urlsplit(url).hostname
    robots=reader._robot(host)
    def permitted(target):
        return reader.policy.permitted(target) and urlsplit(target).hostname==host and (robots is True or isinstance(robots,RobotFileParser) and robots.can_fetch('TenderScout',target))
    if not permitted(url):raise ResearchBlocked('robots_disallow_or_unavailable')
    original=reader.get(url)
    if original['content_type']!='text/html':raise ResearchBlocked('browser_not_html')
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,timeout=timeout_ms)
        try:
            context=browser.new_context(accept_downloads=False,service_workers='block',user_agent='TenderScout/0.1 (read-only official tender research)')
            count=0;deadline=time.monotonic()+timeout_ms/1000
            def route_request(route):
                nonlocal count
                req=route.request
                if count>=24 or time.monotonic()>deadline or req.method!='GET' or not permitted(req.url) or req.redirected_from or req.resource_type in ('image','font','media','websocket') or (req.is_navigation_request() and req.url!=url):
                    route.abort();return
                count+=1
                try:
                    response=route.fetch(max_redirects=0,timeout=max(1,int((deadline-time.monotonic())*1000)))
                    if 300<=response.status<400:
                        route.abort();return
                    body=response.body()
                    if len(body)>2_000_000:
                        route.abort();return
                    route.fulfill(response=response,body=body)
                except Exception:
                    route.abort()
            context.route('**/*',route_request)
            if hasattr(context,'route_web_socket'):
                context.route_web_socket('**/*',lambda ws:ws.close())
            page=context.new_page()
            page.on('popup',lambda p:p.close())
            response=page.goto(url,wait_until='domcontentloaded',timeout=timeout_ms)
            if not response or response.status!=200 or page.url!=url:raise ResearchBlocked('browser_page_unavailable')
            left=max(1,int((deadline-time.monotonic())*1000))
            text=page.locator('body').inner_text(timeout=left)[:30000]
            if any(x in text.casefold() for x in ('captcha','verify you are human','access denied','sign in to continue')):raise ResearchBlocked('browser_access_restricted')
            html=page.content().encode('utf-8')
            if len(html)>2_000_000:raise ResearchBlocked('browser_response_too_large')
            return html,text
        finally:browser.close()
