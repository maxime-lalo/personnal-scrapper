import hmac
import logging

from flask import Flask, Response, request

from category_mapper import torznab_to_ygg, ygg_to_torznab
from config import config
from scraper import CookieExpiredError, FlareSolverrError, YggScraper
from torznab import build_caps_xml, build_error_xml, build_search_results_xml

app = Flask(__name__)

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

scraper = YggScraper()


def xml_response(xml: str, status: int = 200) -> Response:
    return Response(xml, status=status, content_type="application/xml; charset=utf-8")


def validate_api_key() -> str | None:
    """Valide l'API key. Retourne un XML d'erreur si invalide, None si OK."""
    apikey = request.args.get("apikey", "")
    if not hmac.compare_digest(apikey, config.TORZNAB_API_KEY):
        return build_error_xml(100, "Invalid API Key")
    return None


@app.route("/api")
def api():
    t = request.args.get("t", "")

    if t == "caps":
        return xml_response(build_caps_xml())

    auth_error = validate_api_key()
    if auth_error:
        return xml_response(auth_error)

    if t in ("search", "tvsearch", "movie", "music", "book"):
        return handle_search(t)

    return xml_response(build_error_xml(202, f"No such function '{t}'"))


def handle_search(search_type: str) -> Response:
    query = request.args.get("q", "")
    cat_param = request.args.get("cat", "")
    limit = min(int(request.args.get("limit", "50")), 100)
    offset = int(request.args.get("offset", "0"))
    season = request.args.get("season", "")
    ep = request.args.get("ep", "")

    # Pour tvsearch : enrichir la query avec SxxExx
    if search_type == "tvsearch" and query:
        if season:
            query += f" S{int(season):02d}"
            if ep:
                query += f"E{int(ep):02d}"

    # Résoudre catégories Torznab → YGG
    ygg_sub_categories = []
    if cat_param:
        for cat_id_str in cat_param.split(","):
            try:
                cat_id = int(cat_id_str.strip())
                ygg_sub_categories.extend(torznab_to_ygg(cat_id))
            except ValueError:
                continue

    try:
        # Si on a des sous-catégories YGG spécifiques, chercher pour chacune
        # Sinon, chercher sans filtre de catégorie
        if ygg_sub_categories:
            all_results = []
            seen_links = set()
            for sub_cat in ygg_sub_categories[:3]:  # Limiter à 3 requêtes max
                results = scraper.search(
                    query=query,
                    sub_category=sub_cat,
                    offset=offset,
                    limit=limit,
                )
                for r in results:
                    if r["link"] not in seen_links:
                        seen_links.add(r["link"])
                        all_results.append(r)
            results = all_results[:limit]
        else:
            results = scraper.search(
                query=query,
                offset=offset,
                limit=limit,
            )

        # Mapper catégories YGG → Torznab + construire URL de download
        apikey = request.args.get("apikey", "")
        base_url = request.url_root.rstrip("/")
        for item in results:
            ygg_cat = item.pop("ygg_category_id", None)
            if ygg_cat:
                item["torznab_category"] = ygg_to_torznab(ygg_cat)
            else:
                item["torznab_category"] = 8000

            torrent_id = item.get("torrent_id")
            if torrent_id:
                item["download_url"] = f"{base_url}/api/download?apikey={apikey}&id={torrent_id}"

        xml = build_search_results_xml(results, offset=offset)
        return xml_response(xml)

    except CookieExpiredError as e:
        logger.error("Cookie expiré: %s", e)
        return xml_response(build_error_xml(100, str(e)))

    except FlareSolverrError as e:
        logger.error("Erreur FlareSolverr: %s", e)
        return xml_response(build_error_xml(900, str(e)))

    except Exception as e:
        logger.exception("Erreur inattendue")
        return xml_response(build_error_xml(900, f"Internal error: {e}"))


@app.route("/api/download")
def download():
    auth_error = validate_api_key()
    if auth_error:
        return xml_response(auth_error)

    torrent_id = request.args.get("id")
    if not torrent_id:
        return xml_response(build_error_xml(200, "Missing parameter: id"))

    try:
        torrent_id = int(torrent_id)
    except ValueError:
        return xml_response(build_error_xml(201, "Invalid parameter: id"))

    try:
        data = scraper.download_torrent_raw(torrent_id)
        if data:
            return Response(
                data,
                content_type="application/x-bittorrent",
                headers={"Content-Disposition": f"attachment; filename={torrent_id}.torrent"},
            )

        return xml_response(build_error_xml(900, "Failed to download torrent file"))

    except CookieExpiredError as e:
        logger.error("Cookie expiré: %s", e)
        return xml_response(build_error_xml(100, str(e)))

    except FlareSolverrError as e:
        logger.error("Erreur FlareSolverr: %s", e)
        return xml_response(build_error_xml(900, str(e)))

    except Exception as e:
        logger.exception("Erreur download")
        return xml_response(build_error_xml(900, f"Internal error: {e}"))


@app.route("/health")
def health():
    return Response("OK", content_type="text/plain")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=config.TORZNAB_PORT, debug=config.LOG_LEVEL == "DEBUG")
