import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

from .sources import gradle_user_home

_USER_AGENT = "ForgeMCP"
_PAGE_SIZE = 8000
_sitemap_cache = None
_lwjgl_cache = {}
_MIXIN_WIKI = "https://github.com/SpongePowered/Mixin/wiki/"
_MIXIN_RAW = "https://raw.githubusercontent.com/wiki/SpongePowered/Mixin/"
_MIXIN_PAGES = {
    "Advanced-Mixin-Usage---Callback-Injectors": "inject callback cancellable CallbackInfo target method",
    "Injection-Point-Reference": "At HEAD RETURN TAIL INVOKE FIELD NEW ordinal slice shift",
    "Mixin-Java-System-Properties": "debug export verbose audit troubleshooting",
    "Mixins-on-Minecraft-Forge": "setup Gradle MixinGradle configuration config refmap annotation processor",
    "Introduction-to-Mixins---Obfuscation-and-Mixins": "mapping mappings remap obfuscation refmap",
}


class _ValidatedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, validator):
        super().__init__()
        self.validator = validator

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.validator(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url, validator, max_bytes=1500000):
    validator(url)
    opener = urllib.request.build_opener(_ValidatedRedirect(validator))
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with opener.open(request, timeout=15) as response:
        validator(response.geturl())
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("remote document exceeds size limit")
    return data.decode("utf-8", "replace")


def _forge_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "docs.minecraftforge.net":
        raise ValueError(f"blocked Forge documentation redirect: {url}")
    if parsed.path != "/en/1.20.1" and not parsed.path.startswith("/en/1.20.1/"):
        raise ValueError(f"blocked Forge documentation path: {url}")


def _khronos_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc not in {"registry.khronos.org", "khronos.org", "www.khronos.org"}:
        raise ValueError(f"blocked Khronos redirect: {url}")


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skip += 1
        elif not self.skip and tag in {"p", "div", "br", "li", "tr", "pre", "h1", "h2", "h3", "h4", "table"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.skip:
            self.skip -= 1
        elif not self.skip and tag in {"p", "div", "li", "tr", "pre", "h1", "h2", "h3", "h4", "table"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        text = "".join(self.parts).replace("\xa0", " ")
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def _html_text(html, fragment_pattern=None):
    if fragment_pattern:
        match = re.search(fragment_pattern, html, re.IGNORECASE | re.DOTALL)
        if match:
            html = match.group(1)
    parser = _TextParser()
    parser.feed(html)
    return parser.text()


def _title(html, fallback):
    match = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.IGNORECASE | re.DOTALL)
    if not match:
        match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    if not match:
        return fallback
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", match.group(1))).strip() or fallback


def _page(text, offset):
    if not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    end = min(len(text), offset + _PAGE_SIZE)
    return text[offset:end], end, end < len(text)


def forge_sitemap():
    global _sitemap_cache
    if _sitemap_cache is not None:
        return _sitemap_cache
    xml_text = _fetch("https://docs.minecraftforge.net/en/1.20.1/sitemap.xml", _forge_url)
    root = ElementTree.fromstring(xml_text)
    entries = []
    for loc in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
        url = (loc.text or "").strip()
        _forge_url(url)
        path = urllib.parse.urlparse(url).path
        slug = path.rstrip("/").rsplit("/", 1)[-1] or "index"
        title = slug.replace("-", " ").replace("_", " ")
        entries.append({"url": url, "path": path, "title": title})
    _sitemap_cache = entries
    return entries


def forge_docs_search(query):
    if not isinstance(query, str) or not query.strip():
        return {"ok": False, "error": "query must be a non-empty string"}
    needle = query.strip().lower()
    if len(needle) > 120:
        return {"ok": False, "error": "query is too long"}
    try:
        entries = forge_sitemap()
    except (ValueError, urllib.error.URLError, ElementTree.ParseError, OSError) as exc:
        return {"ok": False, "error": f"could not load Forge sitemap: {exc}"}
    scored = []
    for entry in entries:
        haystack = f"{entry['title']} {entry['path']}".lower()
        if needle in haystack:
            score = (needle not in entry["title"].lower(), haystack.index(needle), entry["path"])
            scored.append((score, entry))
    results = [dict(entry) for _, entry in sorted(scored, key=lambda item: item[0])[:15]]
    return {"ok": True, "query": query, "count": len(results), "results": results}


def _normalize_forge_path(path):
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty string")
    value = path.strip()
    parsed = urllib.parse.urlparse(value)
    if parsed.netloc:
        _forge_url(value)
        value = parsed.path
    if not value.startswith("/"):
        value = "/" + value
    if not value.startswith("/en/1.20.1/"):
        value = "/en/1.20.1" + value
    if ".." in value or not re.fullmatch(r"/en/1\.20\.1/[A-Za-z0-9_./-]*", value):
        raise ValueError("invalid Forge documentation path")
    if not value.endswith("/"):
        value += "/"
    return value


def forge_docs_read(path, offset=0):
    try:
        normalized = _normalize_forge_path(path)
        entries = forge_sitemap()
        entry = next((item for item in entries if item["path"] == normalized), None)
        if entry is None:
            return {"ok": False, "error": f"path is not in the official Forge 1.20.1 sitemap: {normalized}"}
        html = _fetch(entry["url"], _forge_url)
        text = _html_text(html, r"<article[^>]*>(.*?)</article>")
        excerpt, next_offset, has_more = _page(text, offset)
    except (ValueError, urllib.error.URLError, ElementTree.ParseError, OSError) as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "path": normalized,
        "url": entry["url"],
        "title": _title(html, entry["title"]),
        "offset": offset,
        "next_offset": next_offset,
        "has_more": has_more,
        "text": excerpt,
    }


def _lwjgl_source_jar():
    base = gradle_user_home() / "caches" / "modules-2" / "files-2.1" / "org.lwjgl" / "lwjgl-opengl" / "3.3.1"
    if not base.is_dir():
        return None
    matches = sorted(base.glob("*/*sources.jar"))
    return matches[0] if matches else None


def _lwjgl_signatures(symbol):
    jar = _lwjgl_source_jar()
    if jar is None:
        return [], None
    key = (str(jar), symbol)
    if key not in _lwjgl_cache:
        found = []
        try:
            with zipfile.ZipFile(jar) as zf:
                for name in sorted(n for n in zf.namelist() if n.startswith("org/lwjgl/opengl/") and n.endswith(".java")):
                    text = zf.read(name).decode("utf-8", "replace")
                    if symbol + "(" not in text:
                        continue
                    for number, line in enumerate(text.splitlines(), 1):
                        stripped = line.strip()
                        if symbol + "(" in stripped and ("public static" in stripped or stripped.startswith("static ")):
                            found.append({"class": name.rsplit("/", 1)[-1].removesuffix(".java"), "line": number, "signature": stripped})
                            if len(found) >= 20:
                                break
                    if len(found) >= 20:
                        break
        except zipfile.BadZipFile:
            found = []
        _lwjgl_cache[key] = found
    return list(_lwjgl_cache[key]), str(jar)


def opengl_reference(symbol, offset=0):
    if not isinstance(symbol, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", symbol):
        return {"ok": False, "error": "symbol must be an OpenGL or GLSL identifier"}
    url = f"https://registry.khronos.org/OpenGL-Refpages/gl4/html/{symbol}.xhtml"
    try:
        html = _fetch(url, _khronos_url, max_bytes=500000)
        text = _html_text(html)
        excerpt, next_offset, has_more = _page(text, offset)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"ok": False, "error": f"no Khronos OpenGL 4 reference page for {symbol}"}
        return {"ok": False, "error": f"could not load Khronos reference: {exc}"}
    except (ValueError, urllib.error.URLError, ElementTree.ParseError, OSError) as exc:
        return {"ok": False, "error": str(exc)}
    signatures, lwjgl_source = _lwjgl_signatures(symbol)
    return {
        "ok": True,
        "symbol": symbol,
        "url": url,
        "title": _title(html, symbol),
        "offset": offset,
        "next_offset": next_offset,
        "has_more": has_more,
        "text": excerpt,
        "lwjgl_version": "3.3.1" if lwjgl_source else None,
        "lwjgl_source": lwjgl_source,
        "lwjgl_signatures": signatures,
        "lwjgl_note": "LWJGL signatures do not guarantee driver or game-context support",
        "specification_links": {
            "opengl_4_6_core": "https://registry.khronos.org/OpenGL/specs/gl/glspec46.core.pdf",
            "glsl_4_60": "https://registry.khronos.org/OpenGL/specs/gl/GLSLangSpec.4.60.pdf",
        },
    }


def mixin_docs(query, page="", offset=0):
    if not page:
        needle = query.strip().casefold()
        if not needle:
            return {"ok": False, "error": "query must be non-empty"}
        results = [
            {"page": slug, "url": _MIXIN_WIKI + slug}
            for slug, keywords in _MIXIN_PAGES.items()
            if all(word in (slug + " " + keywords).casefold() for word in needle.split())
        ]
        return {"ok": True, "results": results}
    if page not in _MIXIN_PAGES:
        return {"ok": False, "error": f"unknown Mixin documentation page: {page}"}
    expected = _MIXIN_RAW + page + ".md"

    def validate(url):
        if url != expected:
            raise ValueError("blocked Mixin documentation redirect")

    try:
        text, next_offset, has_more = _page(_fetch(expected, validate), offset)
    except (ValueError, OSError) as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "page": page,
        "url": _MIXIN_WIKI + page,
        "text": text,
        "next_offset": next_offset,
        "has_more": has_more,
    }
