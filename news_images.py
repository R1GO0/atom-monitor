"""Extract publisher previews and keep small, local copies for the active feed."""

import hashlib
import ipaddress
import re
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from PIL import Image, ImageOps


MEDIA_RSS = "http://search.yahoo.com/mrss/"
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 24_000_000
FORMATS = {"AVIF", "GIF", "JPEG", "PNG", "WEBP"}
IMAGE_FILE = re.compile(r"[a-f0-9]{24}\.webp")
IMAGE_EXTENSION = re.compile(r"\.(?:avif|gif|jpe?g|png|webp)$", re.I)
DECORATION = re.compile(r"(?:^|[/_.-])(?:logo|avatar|emoji|icon|pixel|spacer|placeholder)(?:$|[/_.-])", re.I)


def image_candidates(base_url, values):
    candidates = []
    for value in values:
        if not value:
            continue
        try:
            parsed = urlsplit(urljoin(base_url, value.strip()))
            if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
                continue
        except ValueError:
            continue
        if DECORATION.search(parsed.path) or parsed.path.casefold().endswith(".svg"):
            continue
        url = urlunsplit(parsed._replace(fragment=""))
        if url not in candidates:
            candidates.append(url)
        if len(candidates) == 3:
            break
    return candidates


def html_image_candidates(attributes):
    if "emoji" in (attributes.get("class") or "").split():
        return []
    for dimension in ("width", "height"):
        value = attributes.get(dimension) or ""
        if value.isdecimal() and len(value) < 6 and int(value) < 64:
            return []
    srcset = attributes.get("data-srcset") or attributes.get("srcset") or ""
    variants = [part.strip().split()[0] for part in srcset.split(",") if part.strip() and not srcset.startswith("data:")]
    return [attributes.get("data-src"), attributes.get("data-original"), attributes.get("src"), *variants]


def feed_image_candidates(entry):
    for element in entry.iter():
        tag = element.tag.rsplit("}", 1)[-1].lower()
        attrs = element.attrib
        if element.tag.startswith(f"{{{MEDIA_RSS}}}") and tag == "thumbnail":
            yield attrs.get("url")
        elif tag in {"enclosure", "link", "content"}:
            url = attrs.get("url") or attrs.get("href") or attrs.get("src") or ""
            media_type = attrs.get("type", "").lower()
            enclosure = tag == "enclosure" or attrs.get("rel") == "enclosure"
            if url and (attrs.get("medium") == "image" or media_type.startswith("image/")
                        or (enclosure and not media_type and IMAGE_EXTENSION.search(url.split("?", 1)[0]))):
                yield url
        elif tag == "img":
            yield from html_image_candidates(attrs)
        elif tag == "image":
            yield attrs.get("href") or next(
                (child.text for child in element if child.tag.rsplit("}", 1)[-1].lower() == "url"), None
            )


def public_image_url(url):
    try:
        parsed = urlsplit(url)
        port = 443 if parsed.scheme == "https" else 80
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password
                or parsed.port not in {None, port}):
            return False
        addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
        ips = {ipaddress.ip_address(row[4][0]) for row in addresses}
        return bool(ips) and all(ip.is_global and not ip.is_multicast for ip in ips)
    except (OSError, ValueError):
        return False


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed):
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, new_url):
        if not self.allowed(new_url):
            raise urllib.error.URLError("Image redirect is unavailable")
        return super().redirect_request(req, fp, code, msg, headers, new_url)


def save_thumbnail(url, folder, robots_allowed, user_agent, write_atomic):
    def allowed(target):
        return public_image_url(target) and robots_allowed(target)

    try:
        if not allowed(url):
            return ""
        opener = urllib.request.build_opener(CheckedRedirect(allowed))
        request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "image/*"})
        with opener.open(request, timeout=8) as response:
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
        if len(data) > MAX_DOWNLOAD_BYTES:
            return ""
        with Image.open(BytesIO(data), formats=list(FORMATS)) as image:
            if min(image.size) < 64 or image.width * image.height > MAX_PIXELS:
                return ""
            preview = ImageOps.exif_transpose(image)
            preview.thumbnail((960, 720))
            output = BytesIO()
            preview.save(output, "WEBP", quality=78)
        thumbnail = output.getvalue()
        name = f"{hashlib.sha256(thumbnail).hexdigest()[:24]}.webp"
        path = folder / name
        if not path.is_file():
            folder.mkdir(parents=True, exist_ok=True)
            write_atomic(path, thumbnail)
        return f"data/images/{name}"
    except (OSError, ValueError, Image.DecompressionBombError):
        return ""


def save_news_images(articles, folder, download):
    pending = []
    for article in articles:
        image_path = article.get("image_path", "")
        name = Path(image_path).name
        if IMAGE_FILE.fullmatch(name) and image_path == f"data/images/{name}" and (folder / name).is_file():
            continue
        article.pop("image_path", None)
        if article.get("image_urls"):
            pending.append(article)

    resolved = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for index in range(3):
            attempts = [
                (article, article["image_urls"][index]) for article in pending if index < len(article["image_urls"])
            ]
            if not attempts:
                break
            new_urls = list(dict.fromkeys(url for _, url in attempts if url not in resolved))
            resolved.update(zip(new_urls, pool.map(download, new_urls)))
            pending = []
            for article, url in attempts:
                if resolved[url]:
                    article["image_path"] = resolved[url]
                else:
                    pending.append(article)


def prune_news_images(articles, folder):
    if not folder.is_dir():
        return
    used = {article.get("image_path") for article in articles}
    for path in folder.glob("*.webp"):
        if IMAGE_FILE.fullmatch(path.name) and f"data/images/{path.name}" not in used:
            path.unlink()
