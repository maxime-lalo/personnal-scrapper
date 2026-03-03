import json
import logging
import os
import random
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlencode, urlparse

import requests
from bs4 import BeautifulSoup

from config import config

logger = logging.getLogger(__name__)

SIZE_MULTIPLIERS = {
    "to": 1024**4,
    "go": 1024**3,
    "mo": 1024**2,
    "ko": 1024,
    "o": 1,
}


class FlareSolverrError(Exception):
    pass


class CookieExpiredError(Exception):
    pass


class FlareSolverrClient:
    """Client pour communiquer avec FlareSolverr."""

    def __init__(self):
        self.base_url = config.FLARESOLVERR_URL
        self.session_id = config.FLARESOLVERR_SESSION_ID
        self.max_timeout = config.FLARESOLVERR_MAX_TIMEOUT
        self._session_created = False
        self.last_cookies: list[dict] = []
        self.user_agent: str = ""

    def ensure_session(self) -> None:
        """Crée une session FlareSolverr si elle n'existe pas (idempotent)."""
        if self._session_created:
            return

        try:
            resp = requests.post(
                f"{self.base_url}/v1",
                json={
                    "cmd": "sessions.create",
                    "session": self.session_id,
                },
                timeout=30,
            )
            data = resp.json()
            if data.get("status") == "ok" or "already exists" in data.get(
                "message", ""
            ):
                self._session_created = True
                logger.info("Session FlareSolverr '%s' prête", self.session_id)
            else:
                logger.warning("Réponse session create: %s", data)
                self._session_created = True
        except requests.RequestException as e:
            raise FlareSolverrError(f"FlareSolverr indisponible: {e}") from e

    def destroy_session(self) -> None:
        """Détruit la session FlareSolverr."""
        try:
            requests.post(
                f"{self.base_url}/v1",
                json={
                    "cmd": "sessions.destroy",
                    "session": self.session_id,
                },
                timeout=10,
            )
        except requests.RequestException:
            pass
        self._session_created = False

    def get(self, url: str, cookies: list[dict] | None = None) -> str:
        """Effectue un GET via FlareSolverr et retourne le HTML."""
        self.ensure_session()

        payload = {
            "cmd": "request.get",
            "url": url,
            "session": self.session_id,
            "maxTimeout": self.max_timeout,
        }
        if cookies:
            payload["cookies"] = cookies

        for attempt in range(2):
            try:
                resp = requests.post(
                    f"{self.base_url}/v1",
                    json=payload,
                    timeout=self.max_timeout / 1000 + 30,
                )
                data = resp.json()

                if data.get("status") == "ok":
                    solution = data["solution"]
                    self.last_cookies = solution.get("cookies", [])
                    self.user_agent = solution.get("userAgent", "")
                    return solution["response"]

                message = data.get("message", "")
                if "session not found" in message.lower() and attempt == 0:
                    logger.warning("Session expirée, recréation...")
                    self._session_created = False
                    self.ensure_session()
                    continue

                raise FlareSolverrError(
                    f"FlareSolverr erreur: {message}"
                )

            except requests.RequestException as e:
                if attempt == 0:
                    logger.warning("Erreur FlareSolverr, retry: %s", e)
                    time.sleep(2)
                    continue
                raise FlareSolverrError(
                    f"FlareSolverr indisponible après retry: {e}"
                ) from e

        raise FlareSolverrError("Échec après retries")

    def post(self, url: str, post_data: str, cookies: list[dict] | None = None) -> str:
        """Effectue un POST via FlareSolverr et retourne le HTML."""
        self.ensure_session()

        payload = {
            "cmd": "request.post",
            "url": url,
            "postData": post_data,
            "session": self.session_id,
            "maxTimeout": self.max_timeout,
        }
        if cookies:
            payload["cookies"] = cookies

        try:
            resp = requests.post(
                f"{self.base_url}/v1",
                json=payload,
                timeout=self.max_timeout / 1000 + 30,
            )
            data = resp.json()

            if data.get("status") == "ok":
                solution = data["solution"]
                self.last_cookies = solution.get("cookies", [])
                self.user_agent = solution.get("userAgent", "")
                return solution["response"]

            raise FlareSolverrError(
                f"FlareSolverr POST erreur: {data.get('message', '')}"
            )
        except requests.RequestException as e:
            raise FlareSolverrError(
                f"FlareSolverr indisponible (POST): {e}"
            ) from e


class YggScraper:
    """Scraper pour les résultats de recherche YggTorrent."""

    def __init__(self):
        self.client = FlareSolverrClient()
        self.base_url = config.YGG_BASE_URL.rstrip("/")
        self._last_request_time = 0.0
        self._cookies: list[dict] | None = None

    def search(
        self,
        query: str = "",
        category: int | None = None,
        sub_category: int | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[dict]:
        """Recherche des torrents sur YGG et retourne les résultats parsés."""
        self._rate_limit()

        url = self._build_search_url(query, category, sub_category, offset)
        cookies = self._get_cookies()

        logger.info("Recherche YGG: %s", url)
        logger.debug("Cookies envoyés: %s", cookies)

        try:
            html = self.client.get(url, cookies=cookies)
        except FlareSolverrError:
            raise

        try:
            self._ensure_logged_in(html)
        except CookieExpiredError:
            if not self._has_credentials():
                raise
            logger.info("Cookie expiré, re-login + retry de la recherche...")
            self.login()
            self._rate_limit()
            cookies = self._get_cookies()
            html = self.client.get(url, cookies=cookies)
            self._ensure_logged_in(html)

        results = self._parse_results(html)
        return results[:limit]

    def download_torrent_raw(self, torrent_id: int) -> bytes | None:
        """Télécharge le .torrent avec les cookies de la session FlareSolverr.

        FlareSolverr ne gère pas les fichiers binaires, donc on utilise
        les cookies (cf_clearance + ygg_) récupérés lors de la dernière
        requête FlareSolverr pour faire un download direct avec requests.
        """
        # S'assurer qu'on a des cookies FlareSolverr (faire un ping si besoin)
        if not self.client.last_cookies:
            logger.info("Pas de cookies FlareSolverr, initialisation...")
            self.client.get(self.base_url, cookies=self._get_cookies())

        self._rate_limit()

        url = f"{self.base_url}/engine/download_torrent?id={torrent_id}"

        # Construire les cookies depuis la session FlareSolverr
        cookies = {}
        for c in self.client.last_cookies:
            cookies[c["name"]] = c["value"]
        # Ajouter les cookies ygg_ depuis notre cascade si absents
        if "ygg_" not in cookies:
            for c in self._get_cookies():
                cookies[c["name"]] = c["value"]

        headers = {}
        if self.client.user_agent:
            headers["User-Agent"] = self.client.user_agent

        logger.info("Download torrent: %s", url)
        logger.debug("Cookies download: %s", list(cookies.keys()))

        try:
            resp = requests.get(
                url,
                cookies=cookies,
                headers=headers,
                timeout=30,
                allow_redirects=True,
            )
            content_type = resp.headers.get("content-type", "")
            if resp.status_code == 200 and "bittorrent" in content_type:
                logger.info("Torrent %s téléchargé (%d bytes)", torrent_id, len(resp.content))
                return resp.content
            logger.warning(
                "Download torrent échoué: status=%s, content-type=%s, body=%s",
                resp.status_code, content_type, resp.text[:200],
            )
            return None
        except requests.RequestException as e:
            logger.error("Erreur download torrent: %s", e)
            return None

    def _build_search_url(
        self,
        query: str,
        category: int | None,
        sub_category: int | None,
        offset: int,
    ) -> str:
        params = {
            "name": query,
            "do": "search",
            "sort": "publish_date",
            "order": "desc",
        }
        if category:
            params["category"] = category
        if sub_category:
            params["sub_category"] = sub_category
        if offset:
            params["page"] = offset // 50 * 50

        return f"{self.base_url}/engine/search?{urlencode(params)}"

    def _parse_results(self, html: str) -> list[dict]:
        soup = BeautifulSoup(html, "lxml")
        results = []

        table = soup.select_one("table.table")
        if not table:
            logger.warning("Aucune table de résultats trouvée")
            return results

        rows = table.select("tbody tr")
        for row in rows:
            try:
                result = self._parse_row(row)
                if result:
                    results.append(result)
            except Exception as e:
                logger.warning("Erreur parsing ligne: %s", e)
                continue

        return results

    def _parse_row(self, row) -> dict | None:
        cells = row.select("td")
        if len(cells) < 9:
            return None

        # Colonne 0: catégorie (div.hidden contient l'ID)
        ygg_category_id = self._parse_category_id(cells[0])

        # Colonne 1: nom + lien vers la page torrent
        name_link = cells[1].select_one("#torrent_name")
        if not name_link:
            return None

        title = name_link.get_text(strip=True)
        href = name_link.get("href", "")
        if href and not href.startswith("http"):
            href = f"{self.base_url}{href}"

        # Colonne 4: âge (date de publication)
        age_cell = cells[4]
        pub_date = self._parse_age(age_cell)

        # Colonne 5: taille
        size_text = cells[5].get_text(strip=True)
        size = self._parse_size(size_text)

        # Colonne 6: complétions (grabs)
        grabs = self._parse_int(cells[6].get_text(strip=True))

        # Colonne 7: seeders
        seeders = self._parse_int(cells[7].get_text(strip=True))

        # Colonne 8: leechers
        leechers = self._parse_int(cells[8].get_text(strip=True))

        # Extraire l'ID torrent depuis l'URL (ex: /torrent/filmvidéo/film/1422893-inception...)
        torrent_id = None
        match = re.search(r"/(\d+)-", href)
        if match:
            torrent_id = int(match.group(1))

        return {
            "title": title,
            "link": href,
            "torrent_id": torrent_id,
            "pub_date": pub_date,
            "size": size,
            "grabs": grabs,
            "seeders": seeders,
            "leechers": leechers,
            "ygg_category_id": ygg_category_id,
        }

    def _parse_size(self, size_str: str) -> int:
        """Parse une taille YGG ('13.96Go') en bytes."""
        match = re.match(r"([\d.,]+)\s*([a-zA-Z]+)", size_str)
        if not match:
            return 0

        value = float(match.group(1).replace(",", "."))
        unit = match.group(2).lower()

        multiplier = SIZE_MULTIPLIERS.get(unit, 1)
        return int(value * multiplier)

    def _parse_category_id(self, cell) -> int | None:
        """Extrait l'ID de sous-catégorie depuis la cellule catégorie.

        Structure HTML:
          <td>
            <div class="hidden">2151</div>
            <a href="...?source=sub_category&id=2151">...</a>
          </td>
        """
        # Méthode 1: div.hidden contient directement l'ID
        hidden_div = cell.select_one("div.hidden")
        if hidden_div:
            text = hidden_div.get_text(strip=True)
            if text.isdigit():
                return int(text)

        # Méthode 2: paramètre id= dans le lien
        link = cell.select_one("a")
        if link:
            href = link.get("href", "")
            match = re.search(r"[?&]id=(\d+)", href)
            if match:
                return int(match.group(1))

        return None

    def _parse_age(self, cell) -> str | None:
        """Extrait la date de publication depuis la cellule âge.

        Structure HTML:
          <td>
            <div class="hidden">1499699705</div>
            <span class="ico_clock-o"></span> 8 ans
          </td>
        """
        hidden_div = cell.select_one("div.hidden")
        if hidden_div:
            ts_text = hidden_div.get_text(strip=True)
            if ts_text.isdigit():
                try:
                    dt = datetime.fromtimestamp(int(ts_text), tz=timezone.utc)
                    return dt.strftime("%a, %d %b %Y %H:%M:%S %z")
                except (ValueError, OSError):
                    pass
        return None

    def _parse_int(self, text: str) -> int:
        cleaned = re.sub(r"[^\d]", "", text)
        return int(cleaned) if cleaned else 0

    def _rate_limit(self) -> None:
        """Applique un délai aléatoire entre les requêtes."""
        now = time.time()
        elapsed = now - self._last_request_time
        delay = random.uniform(config.REQUEST_DELAY_MIN, config.REQUEST_DELAY_MAX)
        if elapsed < delay:
            time.sleep(delay - elapsed)
        self._last_request_time = time.time()

    def login(self) -> None:
        """Authentification automatique via FlareSolverr POST."""
        if not self._has_credentials():
            raise CookieExpiredError(
                "Impossible de se connecter: YGG_USERNAME/YGG_PASSWORD non configurés"
            )

        logger.info("Tentative de login automatique sur YGG...")
        login_url = f"{self.base_url}/auth/process_login"
        post_data = urlencode({
            "id": config.YGG_USERNAME,
            "pass": config.YGG_PASSWORD,
        })

        html = self.client.post(login_url, post_data)

        # Extraire le cookie ygg_ depuis les cookies retournés par FlareSolverr
        ygg_cookie = None
        for cookie in self.client.last_cookies:
            if cookie.get("name") == "ygg_":
                ygg_cookie = cookie["value"]
                break

        if not ygg_cookie:
            # Vérifier les cas d'erreur connus
            if "Mauvais" in html or "401" in html:
                raise CookieExpiredError("Login échoué: identifiants incorrects")
            raise CookieExpiredError(
                f"Login échoué: cookie ygg_ absent de la réponse"
            )

        self._cookies = self._build_cookie_list("ygg_", ygg_cookie)
        self._save_cookies(ygg_cookie)
        logger.info("Login automatique réussi, cookie sauvegardé")

    def _has_credentials(self) -> bool:
        return bool(config.YGG_USERNAME and config.YGG_PASSWORD)

    def _get_cookie_domain(self) -> str:
        hostname = urlparse(self.base_url).hostname
        domain = hostname.removeprefix("www.")
        if not domain.startswith("."):
            domain = "." + domain
        return domain

    def _build_cookie_list(self, name: str, value: str) -> list[dict]:
        return [{"name": name, "value": value, "domain": self._get_cookie_domain()}]

    def _get_cookies(self) -> list[dict]:
        """Retourne les cookies pour FlareSolverr avec fallback en cascade."""
        # 1. Cookies en mémoire
        if self._cookies:
            return self._cookies

        # 2. Fichier persistant
        loaded = self._load_cookies()
        if loaded:
            self._cookies = self._build_cookie_list("ygg_", loaded)
            return self._cookies

        # 3. YGG_COOKIE du .env (fallback)
        if config.YGG_COOKIE:
            cookies = []
            domain = self._get_cookie_domain()
            for pair in config.YGG_COOKIE.split(";"):
                pair = pair.strip()
                if "=" in pair:
                    name, value = pair.split("=", 1)
                    cookies.append({
                        "name": name.strip(),
                        "value": value.strip(),
                        "domain": domain,
                    })
            self._cookies = cookies
            return self._cookies

        # 4. Auto-login si credentials configurés
        if self._has_credentials():
            self.login()
            return self._cookies or []

        return []

    def _load_cookies(self) -> str | None:
        """Charge le cookie ygg_ depuis le fichier persistant."""
        try:
            with open(config.COOKIE_FILE, "r") as f:
                data = json.load(f)
            value = data.get("ygg_")
            if value:
                logger.debug("Cookie chargé depuis %s", config.COOKIE_FILE)
                return value
        except (FileNotFoundError, json.JSONDecodeError, KeyError):
            pass
        return None

    def _save_cookies(self, ygg_value: str) -> None:
        """Sauvegarde le cookie ygg_ dans le fichier persistant."""
        data = {
            "ygg_": ygg_value,
            "updated_at": datetime.now(tz=timezone.utc).isoformat(),
        }
        try:
            os.makedirs(os.path.dirname(config.COOKIE_FILE), exist_ok=True)
            with open(config.COOKIE_FILE, "w") as f:
                json.dump(data, f, indent=2)
            logger.debug("Cookie sauvegardé dans %s", config.COOKIE_FILE)
        except OSError as e:
            logger.warning("Impossible de sauvegarder le cookie: %s", e)

    def _ensure_logged_in(self, html: str) -> None:
        """Vérifie si le cookie de session est valide, re-login si possible."""
        if "isLogged: true" in html or "/user/logout" in html:
            return

        if "isLogged: false" in html or "showLoginForm: true" in html:
            # Invalider les cookies en mémoire
            self._cookies = None
            raise CookieExpiredError(
                "Cookie YGG expiré: isLogged=false détecté"
            )
