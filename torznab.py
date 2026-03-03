import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from category_mapper import get_torznab_categories

TORZNAB_NS = "http://torznab.com/schemas/2015/feed"
ET.register_namespace("torznab", TORZNAB_NS)


def _indent(elem: ET.Element, level: int = 0) -> None:
    """Indente un arbre XML (compatible Python < 3.9)."""
    indent = "\n" + "  " * level
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = indent + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = indent
        for child in elem:
            _indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = indent
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = indent


def _to_xml_string(root: ET.Element) -> str:
    _indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        root, encoding="unicode"
    )


def build_caps_xml() -> str:
    """Construit la réponse XML <caps> pour Prowlarr."""
    caps = ET.Element("caps")

    server = ET.SubElement(caps, "server", title="YggTorrent Torznab")
    server.set("version", "1.0")

    limits = ET.SubElement(caps, "limits", default="50", max="100")

    searching = ET.SubElement(caps, "searching")
    for mode in ("search", "tv-search", "movie-search", "music-search", "book-search"):
        ET.SubElement(
            searching,
            mode,
            available="yes",
            supportedParams="q",
        )

    categories_el = ET.SubElement(caps, "categories")
    for cat in get_torznab_categories():
        ET.SubElement(
            categories_el,
            "category",
            id=str(cat["id"]),
            name=cat["name"],
        )

    return _to_xml_string(caps)


def build_search_results_xml(
    items: list[dict], offset: int = 0, total: int | None = None
) -> str:
    """Construit le flux RSS 2.0 avec les résultats de recherche Torznab."""
    if total is None:
        total = len(items)

    rss = ET.Element("rss")
    rss.set("version", "2.0")

    channel = ET.SubElement(rss, "channel")

    response = ET.SubElement(channel, "response")
    response.set("offset", str(offset))
    response.set("total", str(total))

    for item_data in items:
        item = ET.SubElement(channel, "item")

        ET.SubElement(item, "title").text = item_data.get("title", "")
        ET.SubElement(item, "guid").text = item_data.get("link", "")

        # link et enclosure pointent vers notre endpoint de download
        download_url = item_data.get("download_url", item_data.get("link", ""))
        ET.SubElement(item, "link").text = download_url

        if "pub_date" in item_data:
            ET.SubElement(item, "pubDate").text = item_data["pub_date"]

        if "size" in item_data:
            ET.SubElement(item, "size").text = str(item_data["size"])

        enclosure = ET.SubElement(item, "enclosure")
        enclosure.set("url", download_url)
        enclosure.set("length", str(item_data.get("size", 0)))
        enclosure.set("type", "application/x-bittorrent")

        attrs = {
            "category": item_data.get("torznab_category", 8000),
            "seeders": item_data.get("seeders", 0),
            "leechers": item_data.get("leechers", 0),
            "peers": item_data.get("seeders", 0) + item_data.get("leechers", 0),
            "grabs": item_data.get("grabs", 0),
            "downloadvolumefactor": 1,
            "uploadvolumefactor": 1,
        }

        for attr_name, attr_value in attrs.items():
            attr_el = ET.SubElement(item, f"{{{TORZNAB_NS}}}attr")
            attr_el.set("name", attr_name)
            attr_el.set("value", str(attr_value))

    return _to_xml_string(rss)


def build_error_xml(code: int, description: str) -> str:
    """Construit une réponse d'erreur Torznab."""
    error = ET.Element("error")
    error.set("code", str(code))
    error.set("description", description)
    return _to_xml_string(error)
