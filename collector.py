#!/usr/bin/env python3
"""Collect public RSS/Atom metadata for the Atom-Monitor static site."""

from __future__ import annotations

import hashlib
import html
import itertools
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.robotparser
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile

from news_analysis import COMPANY_PATTERNS, REGIONS, STAGES, TOPICS, analyze, build_tracker, deduplicate
from news_images import (
    MEDIA_RSS, CheckedRedirect, feed_image_candidates, html_image_candidates, image_candidates,
    prune_news_images, public_image_url, save_news_images, save_thumbnail,
)
from sources import SOURCES

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "data" / "news.json"
MONITOR_OUTPUT = OUTPUT.with_name("monitor.xml")
USER_AGENT = "AtomMonitor/1.0 (polite RSS reader; respects robots.txt)"
MAX_ITEMS_PER_SOURCE = 80
MAX_AGE_DAYS = 60
TIMEOUT_SECONDS = 12


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[str] = []
        self.images: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        href = attributes.get("href") or ""
        if tag == "a" and href.startswith(("http://", "https://")):
            self.links.append(href)
        elif tag == "img":
            self.images.extend(html_image_candidates(attributes))


class FeedLinkExtractor(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "link":
            return
        attributes = {key.lower(): value or "" for key, value in attrs}
        rel = attributes.get("rel", "").lower().split()
        media = attributes.get("type", "").lower()
        href = attributes.get("href", "")
        if href and "alternate" in rel and ("rss" in media or "atom" in media or "xml" in media):
            self.links.append(urllib.parse.urljoin(self.base_url, href))


class TelegramListingExtractor(HTMLParser):
    """Extract text posts from Telegram's public channel preview page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.container_depth = 0
        self.content_depth = 0
        self.current: dict | None = None
        self.articles: list[dict] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {key.lower(): value or "" for key, value in attrs}
        classes = set(attributes.get("class", "").split())
        if self.current is None:
            post_id = attributes.get("data-post", "")
            if tag.lower() == "div" and "tgme_widget_message" in classes and post_id:
                self.current = {"url": f"https://t.me/{post_id}", "date": "", "parts": [], "images": []}
                self.container_depth = 1
            return

        if tag.lower() == "div":
            self.container_depth += 1
            if {"tgme_widget_message_text", "js-message_text"}.issubset(classes):
                self.content_depth = 1
            elif self.content_depth:
                self.content_depth += 1
        if self.content_depth and tag.lower() == "br":
            self.current["parts"].append("\n")
        if tag.lower() == "time" and attributes.get("datetime"):
            self.current["date"] = attributes["datetime"]
        if "tgme_widget_message_photo_wrap" in classes:
            photo = re.search(r"""background-image:\s*url\(['"]?([^'")]+)""", attributes.get("style", ""))
            if photo:
                self.current["images"].append(photo[1])

    def handle_data(self, data: str) -> None:
        if self.current is not None and self.content_depth:
            self.current["parts"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "div" or self.current is None:
            return
        if self.content_depth:
            self.content_depth -= 1
        self.container_depth -= 1
        if self.container_depth > 0:
            return

        raw_text = "".join(self.current["parts"])
        segments = [re.sub(r"\s+", " ", part).strip() for part in re.split(r"\n+", raw_text)]
        segments = [part for part in segments if part]
        title_index = next((i for i, part in enumerate(segments) if re.search(r"[а-яёa-z0-9]", part, re.I)), None)
        title = clean_text(segments[title_index], 220) if title_index is not None else ""
        summary = clean_text(" ".join(segments[title_index + 1 :])) if title_index is not None else ""
        self.articles.append({
            "title": title,
            "summary": summary,
            "url": self.current["url"],
            "date": self.current["date"],
            "images": self.current["images"],
        })
        self.current = None
        self.container_depth = 0
        self.content_depth = 0


class ListingExtractor(HTMLParser):
    """Read only semantic article cards from an allowed public listing page."""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.current: dict | None = None
        self.article_depth = 0
        self.captures: list[dict] = []
        self.articles: list[dict] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attributes = {key.lower(): value or "" for key, value in attrs}
        if tag == "article":
            if self.current is None:
                self.current = {"title": "", "summary": "", "url": "", "date": "", "images": []}
            self.article_depth += 1
        if self.current is None:
            return
        if tag in {"h1", "h2", "h3", "h4"}:
            self.captures.append({"tag": tag, "parts": []})
        elif tag == "p":
            self.captures.append({"tag": tag, "parts": []})
        elif tag == "a" and attributes.get("href"):
            self.captures.append({"tag": tag, "parts": [], "href": urllib.parse.urljoin(self.base_url, attributes["href"])})
        elif tag == "time":
            date_value = attributes.get("datetime", "")
            if date_value:
                self.current["date"] = date_value
        elif tag == "img":
            self.current["images"].extend(html_image_candidates(attributes))

    def handle_data(self, data: str) -> None:
        if self.current is None:
            return
        for capture in self.captures:
            capture["parts"].append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.current is not None and tag in {"h1", "h2", "h3", "h4", "p", "a"}:
            for index in range(len(self.captures) - 1, -1, -1):
                capture = self.captures[index]
                if capture["tag"] != tag:
                    continue
                text = " ".join(capture["parts"])
                if tag in {"h1", "h2", "h3", "h4"} and not self.current["title"]:
                    self.current["title"] = text
                elif tag == "p" and not self.current["summary"]:
                    self.current["summary"] = text
                elif tag == "a" and not self.current["url"]:
                    self.current["url"] = capture.get("href", "")
                self.captures.pop(index)
                break
        if tag == "article" and self.current is not None:
            self.article_depth = max(0, self.article_depth - 1)
            if self.article_depth == 0:
                self.current["title"] = self.current["title"] or ""
                self.articles.append(self.current)
                self.current = None
                self.captures.clear()


MONTH_NUMBERS = {
    name: index for index, names in enumerate((
        "jan январь января янв", "feb февраль февраля фев", "mar март марта мар",
        "apr апрель апреля апр", "may май мая", "jun июнь июня июн",
        "jul июль июля июл", "aug август августа авг", "sep sept сентябрь сентября сен сент",
        "oct октябрь октября окт", "nov ноябрь ноября ноя", "dec декабрь декабря дек",
    ), 1) for name in names.split()
}
DATE_PATTERNS = (
    re.compile(r"\b(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})(?:日|\b)"),
    re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](20\d{2}|\d{2})\b"),
    re.compile(r"\b(\d{1,2})\s+([a-zа-я]{3,9})\.?\s+(20\d{2})\b", re.I),
    re.compile(r"\b([a-zа-я]{3,9})\.?\s+(\d{1,2}),?\s+(20\d{2})\b", re.I),
)


def listing_date(text):
    for index, regex in enumerate(DATE_PATTERNS):
        for match in regex.finditer(text):
            first, second, third = match.groups()
            if index == 0:
                year, month, day = int(first), int(second), int(third)
            elif index == 1:
                year, month, day = int(third) + (2000 if len(third) == 2 else 0), int(second), int(first)
            else:
                day, month_name = (first, second) if index == 2 else (second, first)
                name = month_name.casefold()
                year, month, day = int(third), MONTH_NUMBERS.get(name, MONTH_NUMBERS.get(name[:3], 0)), int(day)
            try:
                return datetime(year, month, day, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                continue
    return ""


class LinkedListingExtractor(HTMLParser):
    """Read dated list items whose article links match this publisher's URL pattern."""

    CONTAINERS = {"li", "article", "div", "section", "tr"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, base_url, article_path):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.article_path = re.compile(article_path)
        self.stack = []
        self.articles = []

    def handle_starttag(self, tag, raw_attributes):
        attributes = dict(raw_attributes)
        if tag in self.VOID:
            if tag == "img" and self.stack:
                self.stack[-1]["images"].extend(html_image_candidates(attributes))
            return
        if tag == "li" and self.stack and self.stack[-1]["tag"] == "li":
            self.handle_endtag("li")
        node = {"tag": tag, "text": [], "links": {}, "paragraphs": [], "date": "", "images": []}
        if tag == "time":
            node["date"] = attributes.get("datetime") or ""
        if tag == "a" and attributes.get("href"):
            href = urllib.parse.urljoin(self.base_url, attributes["href"])
            parsed = urllib.parse.urlsplit(href)
            if parsed.scheme in {"http", "https"} and self.article_path.search(parsed.path):
                node["href"] = href
                node["label"] = attributes.get("title") or ""
                node["path"] = parsed.path
        self.stack.append(node)

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.stack and self.stack[-1]["tag"] not in {"script", "style"}:
            self.stack[-1]["text"].append(data.strip())

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                while len(self.stack) > index:
                    self.finish_node()
                return

    def finish_node(self):
        node = self.stack.pop()
        text = " ".join(part for part in node["text"] if part)
        if node["tag"] == "a" and node.get("href"):
            title = max((text, node["label"]), key=len)
            for date_pattern in DATE_PATTERNS:
                date_match = next((match for match in date_pattern.finditer(title) if match.end() == len(title)), None)
                if date_match and date_match.start() > 5:
                    title = title[:date_match.start()].rstrip(" \t[（(·")
                    break
            if len(title) >= 5 and not re.fullmatch(r"читать|подробнее|read more[ .…]*|详情", title, re.I):
                node["links"][node["href"]] = (title, node["path"])
        if node["tag"] == "p" and len(text) > 24:
            node["paragraphs"].append(text)
        if node["tag"] in self.CONTAINERS and len(node["links"]) == 1 and len(text) <= 1400:
            url, (title, path) = next(iter(node["links"].items()))
            published = parse_date(node["date"]) or listing_date(text) or listing_date(path.replace("_", "/"))
            if published:
                summary = next((p for p in node["paragraphs"] if p != title), "")
                self.articles.append({"url": url, "title": title, "summary": summary, "date": published,
                                      "images": node["images"]})
        if self.stack:
            parent = self.stack[-1]
            parent["text"].append(text)
            parent["paragraphs"].extend(node["paragraphs"])
            parent["images"].extend(node["images"])
            for url, card in node["links"].items():
                if url not in parent["links"] or len(card[0]) > len(parent["links"][url][0]):
                    parent["links"][url] = card
            parent["date"] = parent["date"] or node["date"]


def robots_can_fetch(url: str, cache: dict[str, urllib.robotparser.RobotFileParser | None],
                     opener=urllib.request.urlopen) -> bool | None:
    parsed = urllib.parse.urlsplit(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in cache:
        robots_url = urllib.parse.urljoin(origin, "/robots.txt")
        parser = urllib.robotparser.RobotFileParser(robots_url)
        try:
            with opener(urllib.request.Request(robots_url, headers={"User-Agent": USER_AGENT}), timeout=TIMEOUT_SECONDS) as response:
                content = response.read(256_000).decode("utf-8", "replace")
            parser.parse(content.splitlines())
            cache[origin] = parser
        except urllib.error.HTTPError as error:
            if error.code == 404:
                parser.parse([])
                cache[origin] = parser
            else:
                print(f"  robots.txt недоступен ({error.code}); пропуск домена")
                cache[origin] = None
        except Exception as error:  # DNS and timeouts: fail closed for this host.
            print(f"  не удалось прочитать robots.txt; пропуск домена: {error}")
            cache[origin] = None
    parser = cache[origin]
    if parser is None:
        return None
    return parser.can_fetch(USER_AGENT, url)


def fetch(url: str, accept: str = "application/atom+xml, application/rss+xml, application/xml, text/xml, text/html;q=0.8") -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read(2_500_000)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1].lower()


def child_text(node: ET.Element, names: tuple[str, ...]) -> str:
    for child in list(node):
        if local_name(child.tag) in names:
            if child.text and child.text.strip():
                return child.text.strip()
            # Atom links use href instead of text.
            href = child.attrib.get("href")
            if href:
                return href.strip()
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def clean_text(value: str, limit: int = 560) -> str:
    parser = TextExtractor()
    try:
        parser.feed(value)
        plain = " ".join(parser.parts)
    except Exception:
        plain = value
    plain = html.unescape(plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) > limit:
        sentence_end = max(plain.rfind(mark, 0, limit) for mark in (". ", "! ", "? ", "。", "！", "？"))
        last_space = plain.rfind(" ", limit * 4 // 5, limit)
        plain = plain[: sentence_end + 1] if sentence_end > limit // 2 else plain[: last_space if last_space > 0 else limit].rstrip(" ,;:") + "…"
    return plain


def parse_date(value: str) -> str | None:
    if not value:
        return None
    candidates = [value.strip()]
    if candidates[0].endswith("Z"):
        candidates.append(candidates[0][:-1] + "+00:00")
    for candidate in candidates:
        try:
            parsed = datetime.fromisoformat(candidate)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        except ValueError:
            pass
        try:
            # IAEA's RSS uses a two-digit year and omits the timezone.
            parsed = datetime.strptime(candidate, "%y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            return parsed.isoformat(timespec="seconds").replace("+00:00", "Z")
        except ValueError:
            pass
        try:
            parsed = parsedate_to_datetime(candidate)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        except (TypeError, ValueError, OverflowError):
            pass
    return listing_date(value) or None


def canonical_url(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    query = [(key, val) for key, val in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True) if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid", "ref", "source"}]
    return urllib.parse.urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), urllib.parse.urlencode(sorted(query)), ""))


def detect_language(text: str, default: str) -> str:
    cyrillic = len(re.findall(r"[а-яё]", text.casefold()))
    latin = len(re.findall(r"[a-z]", text.casefold()))
    han = len(re.findall(r"[\u3400-\u9fff]", text))
    if han and (default == "zh" or 2 * han >= max(cyrillic, latin)):
        return "zh"
    if cyrillic or latin:
        return "ru" if cyrillic >= latin else "en"
    return default


def article_record(source, title, summary, url, published, category="", author=""):
    return {
        "id": hashlib.sha256(canonical_url(url).encode("utf-8")).hexdigest()[:16],
        "title": title, "summary": summary, "url": url, "published_at": published,
        "source_id": source["id"], "source": source["name"], "source_category": category,
        "author": clean_text(author, 120), "language": detect_language(f"{title} {summary}", source["language"]),
    }


def is_recent(published, now):
    return now - timedelta(days=MAX_AGE_DAYS) <= datetime.fromisoformat(published.replace("Z", "+00:00")) <= now + timedelta(days=1)


def get_feed_entries(payload: bytes, feed_url: str, source: dict) -> list[dict]:
    root = ET.fromstring(payload)
    if local_name(root.tag) not in {"rss", "feed", "rdf"}:
        raise ValueError("Сервер не вернул RSS или Atom")
    entries = [element for element in root.iter() if local_name(element.tag) in {"item", "entry"}]
    now = datetime.now(timezone.utc)
    result = []
    for entry in entries[:MAX_ITEMS_PER_SOURCE]:
        title = clean_text(child_text(entry, ("title",)), 220)
        raw_link = next((
            (node.attrib.get("href") or node.text or "").strip() for node in entry
            if local_name(node.tag) == "link" and node.get("rel", "alternate") == "alternate"
            and (node.attrib.get("href") or node.text or "").strip()
        ), "") or child_text(entry, ("guid", "id"))
        if not raw_link:
            continue
        link = urllib.parse.urljoin(feed_url, html.unescape(raw_link.strip()))
        if urllib.parse.urlsplit(link).scheme not in {"https", "http"}:
            continue
        raw_summary = child_text(entry, ("summary", "description", "encoded", "content", "subtitle"))
        summary = clean_text(raw_summary)
        published = parse_date(child_text(entry, ("published", "pubdate", "updated", "date", "issued")))
        if not title or not published:
            continue
        if not is_recent(published, now):
            continue
        category = " ".join(node.text or node.get("term", "") for node in entry if local_name(node.tag) == "category")
        author = child_text(entry, ("author", "creator"))
        article = article_record(source, title, summary, link, published, category, author)
        excerpt = TextExtractor()
        for node in entry:
            if local_name(node.tag) in {"summary", "description", "encoded", "content", "subtitle"} and node.text:
                excerpt.feed(node.text)
        images = image_candidates(link, itertools.chain(feed_image_candidates(entry), excerpt.images))
        if images:
            article["image_urls"] = images
        if not source.get("primary"):
            primary_hosts = {
                (urllib.parse.urlsplit(publisher["site"]).hostname or "").removeprefix("www.")
                for publisher in SOURCES if publisher.get("primary")
            }
            article["publisher_links"] = list(dict.fromkeys(
                href for href in excerpt.links
                if (urllib.parse.urlsplit(href).hostname or "").removeprefix("www.") in primary_hosts
            ))[:3]
        result.append(article)
    return result


def collect_telegram_listing(source: dict, robots_cache: dict) -> list[dict]:
    page_url = source["telegram"]
    if not robots_can_fetch(page_url, robots_cache):
        return []
    payload = fetch(page_url, "text/html,application/xhtml+xml;q=0.9")
    parser = TelegramListingExtractor()
    parser.feed(payload.decode("utf-8", "replace"))
    now = datetime.now(timezone.utc)
    results = []
    for post in parser.articles[:MAX_ITEMS_PER_SOURCE]:
        title = post["title"]
        published = parse_date(post["date"])
        if not title or not published:
            continue
        if not is_recent(published, now):
            continue
        article = article_record(source, title, post["summary"], post["url"], published)
        images = image_candidates(page_url, post["images"])
        if images:
            article["image_urls"] = images
        results.append(article)
    if results:
        print(f"  использована публичная лента Telegram, новостей: {len(results)}")
    return results


def discover_feeds(source: dict, robots_cache: dict) -> list[str]:
    page_url = urllib.parse.urljoin(source["site"], source.get("listing", ""))
    if not robots_can_fetch(page_url, robots_cache):
        return []
    try:
        page = fetch(page_url, "text/html,application/xhtml+xml;q=0.9")
        parser = FeedLinkExtractor(page_url)
        parser.feed(page.decode("utf-8", "replace"))
        return parser.links
    except Exception as error:
        print(f"  автообнаружение RSS недоступно: {error}")
        return []


def collect_source(source: dict, robots_cache: dict) -> tuple[list[dict], dict]:
    urls = list(source["feeds"])
    seen_urls = set(urls)
    articles: list[dict] = []
    feed_succeeded = False
    errors: list[str] = []
    for url in urls:
        permission = robots_can_fetch(url, robots_cache)
        if permission is False:
            print(f"  RSS запрещён robots.txt: {url}")
            continue
        if permission is None:
            if not source.get("public_rss"):
                print(f"  robots.txt недоступен; RSS пропущен: {url}")
                errors.append("robots.txt недоступен")
                continue
            print(f"  robots.txt недоступен; проверяю явно опубликованную RSS-ленту: {url}")
        try:
            items = get_feed_entries(fetch(url), url, source)
            feed_succeeded = True
            if items:
                articles.extend(items)
                break
        except Exception as error:
            print(f"  RSS недоступен: {url} ({error})")
            errors.append(str(error))
        time.sleep(0.15)

    if not articles and not feed_succeeded:
        for url in discover_feeds(source, robots_cache):
            if url in seen_urls:
                continue
            seen_urls.add(url)
            permission = robots_can_fetch(url, robots_cache)
            if permission is not True:
                continue
            try:
                items = get_feed_entries(fetch(url), url, source)
                feed_succeeded = True
                articles.extend(items)
                if articles:
                    break
            except Exception as error:
                print(f"  обнаруженная RSS-лента недоступна: {error}")
                errors.append(str(error))
            time.sleep(0.15)
    if not articles and source.get("telegram"):
        try:
            articles = collect_telegram_listing(source, robots_cache)
        except Exception as error:
            errors.append(str(error))
    if not articles and not feed_succeeded:
        articles, listing_succeeded = collect_html_listing(source, robots_cache)
        feed_succeeded = feed_succeeded or listing_succeeded
    elif source.get("image_listing") and any(not item.get("image_urls") for item in articles):
        cards, _ = collect_html_listing({**source, "listing": source["image_listing"]}, robots_cache)

        def image_lookup_key(url):
            parsed = urllib.parse.urlsplit(canonical_url(url))
            return (parsed.hostname or "").removeprefix("www."), parsed.path.casefold()

        images = {image_lookup_key(card["url"]): card["image_urls"] for card in cards if card.get("image_urls")}
        for article in articles:
            if not article.get("image_urls") and (candidates := images.get(image_lookup_key(article["url"]))):
                article["image_urls"] = candidates
    status = "updated" if articles else "empty" if feed_succeeded else "unavailable"
    return articles, {"status": status, "error": "; ".join(errors)[:240]}


def collect_html_listing(source: dict, robots_cache: dict) -> tuple[list[dict], bool]:
    """Parse allowed listings without opening individual articles."""
    page_url = urllib.parse.urljoin(source["site"], source.get("listing", ""))
    if not robots_can_fetch(page_url, robots_cache):
        return [], False
    try:
        payload = fetch(page_url, "text/html,application/xhtml+xml;q=0.9")
        encoding = re.search(rb"charset\s*=\s*['\"]?([\w-]+)", payload[:4096], re.I)
        charset = encoding[1].decode("ascii") if encoding else "utf-8"
        page = payload.decode(charset, "replace")
        parser = ListingExtractor(page_url)
        parser.feed(page)
        if source.get("article_path"):
            listing = LinkedListingExtractor(page_url, source["article_path"])
            listing.feed(page)
            parser.articles.extend(listing.articles)
    except Exception as error:
        print(f"  HTML-лента недоступна: {error}")
        return [], False

    source_host = (urllib.parse.urlsplit(source["site"]).hostname or "").removeprefix("www.").lower()
    results = {}
    seen_dated_card = False
    now = datetime.now(timezone.utc)
    for card in parser.articles:
        title = clean_text(card["title"], 220)
        summary = clean_text(card["summary"])
        link = card["url"]
        published = parse_date(card["date"])
        if not title or not link or not published:
            continue
        parsed_link = urllib.parse.urlsplit(link)
        link_host = (parsed_link.hostname or "").removeprefix("www.").lower()
        if parsed_link.scheme not in {"https", "http"} or link_host not in {source_host, *source.get("article_hosts", ())}:
            continue
        seen_dated_card = True
        if not is_recent(published, now):
            continue
        key = canonical_url(link)
        if key not in results or (not results[key]["summary"] and summary):
            article = article_record(source, title, summary, link, published)
            if key in results and results[key].get("image_urls"):
                article["image_urls"] = results[key]["image_urls"]
            results[key] = article
        images = image_candidates(page_url, itertools.chain(results[key].get("image_urls", []), card["images"]))
        if images:
            results[key]["image_urls"] = images
    if results:
        print(f"  использована HTML-лента, карточек: {len(results)}")
    return list(results.values())[:MAX_ITEMS_PER_SOURCE], seen_dated_card


def build_payload(previous, collected, now, prune=True):
    all_articles: list[dict] = []
    sources = []
    reviewed_urls = set()
    previous_articles = previous.get("articles", [])
    for source in SOURCES:
        id_ = source["id"]
        items, result = collected.get(id_, ([], {"status": "pending", "error": ""}))
        cached = [article for article in previous_articles if article.get("source_id") == id_]
        cached_by_url = {canonical_url(article["url"]): article for article in cached if article.get("url")}
        combined: dict[str, dict] = {}
        for article in items + cached:
            url = article.get("url", "")
            published = parse_date(article.get("published_at", ""))
            if not url or not published or (prune and not is_recent(published, now)):
                continue
            reviewed_urls.add(url)
            key = canonical_url(url)
            if key not in combined:
                # Re-enrich the cache too, so older JSON uses the same rules as new items.
                normalized = {**article, "published_at": published, "source": source["name"]}
                previous_article = cached_by_url.get(key, {})
                for field in ("summary", "author", "source_category", "publisher_links", "image_path", "image_urls"):
                    if not normalized.get(field) and previous_article.get(field):
                        normalized[field] = previous_article[field]
                analyzed = analyze(normalized, source)
                if analyzed:
                    combined[key] = analyzed
        source_items = sorted(combined.values(), key=lambda item: item["published_at"], reverse=True)[:MAX_ITEMS_PER_SOURCE]
        status = result["status"]
        if status in {"unavailable", "pending"} and source_items:
            status = "cached"
        elif status == "updated" and not source_items:
            status = "empty"
        sources.append({**result, "id": id_, "name": source["name"], "site": source["site"],
                        "group": source["group"], "status": status, "article_count": 0})
        all_articles.extend(source_items)

    trust_order = {"titan-projects": 0, "nrc": 0, "nucnet": 1, "ans": 1, "atomic-energy": 2, "world-nuclear-news": 2}
    rank = {source["id"]: trust_order.get(source["id"], 2 if source.get("primary") else 3) for source in SOURCES}
    articles = deduplicate(all_articles, rank, canonical_url)
    archived_tracker = [{**row, "events": [event for event in row["events"] if event["url"] not in reviewed_urls]}
                        for row in previous.get("tracker", [])]
    sources_by_id = {source["id"]: source for source in sources}
    for article in articles:
        sources_by_id[article["source_id"]]["article_count"] += 1
    return {
        "generated_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "topics": TOPICS,
        "regions": REGIONS,
        "stages": {key: name for key, (name, _) in STAGES.items()},
        "companies": {id_: name for id_, (name, _) in COMPANY_PATTERNS.items()},
        "sources": sources,
        "articles": articles,
        "tracker": build_tracker(articles, archived_tracker),
    }


def build_monitor_feed(articles):
    ET.register_namespace("media", MEDIA_RSS)
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = "Атом-Монитор · компании и проекты"
    site = "https://r1go0.github.io/atom-monitor/"
    ET.SubElement(channel, "link").text = site
    ET.SubElement(channel, "description").text = "Технические новости об отслеживаемых подрядчиках и операторах АЭС."
    for article in sorted(articles, key=lambda a: a["published_at"], reverse=True):
        watched = set(article["companies"])
        if not watched:
            continue
        item = ET.SubElement(channel, "item")
        for key, value in {
            "title": article["title"], "link": article["url"], "guid": article["url"],
            "description": article["summary"],
            "pubDate": format_datetime(datetime.fromisoformat(article["published_at"].replace("Z", "+00:00"))),
        }.items():
            ET.SubElement(item, key).text = value
        for id_ in sorted(watched):
            ET.SubElement(item, "category").text = COMPANY_PATTERNS[id_][0]
        if article.get("image_path"):
            ET.SubElement(item, f"{{{MEDIA_RSS}}}thumbnail", url=urllib.parse.urljoin(site, article["image_path"]))
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n"


def write_atomic(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(data)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    robots_cache: dict[str, urllib.robotparser.RobotFileParser | None] = {}
    try:
        previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        previous = {}

    def collect(source):
        print(f"Проверяю {source['name']}…")
        return source["id"], collect_source(source, robots_cache)

    with ThreadPoolExecutor(max_workers=8) as pool:
        collected = dict(pool.map(collect, SOURCES))
    if not any(result["status"] != "unavailable" for _, result in collected.values()):
        raise SystemExit("Все источники недоступны. Предыдущий снимок ленты сохранён.")

    payload = build_payload(previous, collected, datetime.now(timezone.utc))
    images_folder = OUTPUT.parent / "images"
    image_robots_cache = {}
    image_robots_opener = urllib.request.build_opener(CheckedRedirect(public_image_url))

    def download_preview(url):
        return save_thumbnail(
            url, images_folder, lambda target: robots_can_fetch(target, image_robots_cache, image_robots_opener.open),
            USER_AGENT, write_atomic,
        )

    save_news_images(payload["articles"], images_folder, download_preview)
    print(f"Новостей с сохранёнными изображениями: {sum(bool(article.get('image_path')) for article in payload['articles'])}")
    published_urls = {
        (article["source_id"], canonical_url(article["url"])) for article in payload["articles"]
    }
    for source in payload["sources"]:
        id_ = source["id"]
        items, _ = collected[id_]
        accepted = len({canonical_url(item["url"]) for item in items if (id_, canonical_url(item["url"])) in published_urls})
        print(f"{id_}: {source['status']}; получено {len(items)}, из них в ленте {accepted}; всего в ленте {source['article_count']}")
    write_atomic(OUTPUT, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode())
    write_atomic(MONITOR_OUTPUT, build_monitor_feed(payload["articles"]))
    prune_news_images(payload["articles"], images_folder)
    print(f"Записано новостей: {len(payload['articles'])} → {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
