import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    YGG_BASE_URL = os.getenv("YGG_BASE_URL", "https://www.yggtorrent.org")
    YGG_USERNAME = os.getenv("YGG_USERNAME", "")
    YGG_PASSWORD = os.getenv("YGG_PASSWORD", "")
    YGG_COOKIE = os.getenv("YGG_COOKIE", "")
    COOKIE_FILE = os.getenv("COOKIE_FILE", "/app/data/cookie.json")

    FLARESOLVERR_URL = os.getenv("FLARESOLVERR_URL", "http://localhost:8191")
    FLARESOLVERR_SESSION_ID = os.getenv("FLARESOLVERR_SESSION_ID", "ygg-torznab")
    FLARESOLVERR_MAX_TIMEOUT = int(os.getenv("FLARESOLVERR_MAX_TIMEOUT", "60000"))

    TORZNAB_API_KEY = os.getenv("TORZNAB_API_KEY", "changeme")
    TORZNAB_PORT = int(os.getenv("TORZNAB_PORT", "9117"))

    REQUEST_DELAY_MIN = float(os.getenv("REQUEST_DELAY_MIN", "1.0"))
    REQUEST_DELAY_MAX = float(os.getenv("REQUEST_DELAY_MAX", "3.0"))

    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")


config = Config()
