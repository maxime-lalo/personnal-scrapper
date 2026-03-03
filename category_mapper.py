# Mapping des sous-catégories YggTorrent vers les catégories Torznab (Newznab)
#
# Torznab IDs: https://github.com/Sonarr/Sonarr/wiki/Newznab-Categories
#   2000 = Movies, 3000 = Audio, 4000 = PC, 5000 = TV, 6000 = XXX,
#   7000 = Books, 8000 = Other, 100000 = Console/Games

# YGG parent category IDs
YGG_PARENT_FILM = 2145
YGG_PARENT_AUDIO = 2139
YGG_PARENT_APP = 2144
YGG_PARENT_JEU = 2142
YGG_PARENT_EBOOK = 2140
YGG_PARENT_EMULATION = 2141
YGG_PARENT_GPS = 2143
YGG_PARENT_XXX = 2188

# YGG sub-category → Torznab category
YGG_TO_TORZNAB = {
    # Film/Vidéo (2145)
    2178: 2000,   # Animation → Movies
    2179: 2010,   # Animation Série → Movies/Foreign
    2180: 2040,   # Concert → Movies/HD (closest)
    2181: 2030,   # Documentaire → Movies/SD (closest)
    2182: 5040,   # Emission TV → TV/HD
    2183: 2000,   # Film → Movies
    2184: 2000,   # Spectacle → Movies
    2185: 5000,   # Série TV → TV
    2186: 5070,   # Sport → TV/Anime (using sport mapping)
    2187: 2000,   # Vidéo-clips → Movies

    # Audio/Musique (2139)
    2147: 3030,   # Karaoké → Audio/Audiobook (closest)
    2148: 3000,   # Musique → Audio
    2149: 3000,   # Podcast → Audio
    2150: 3010,   # Samples → Audio/MP3

    # Application (2144)
    2171: 4050,   # Autre → PC/Mobile-Other
    2172: 4020,   # Formation → PC/Mac
    2173: 4000,   # Linux → PC
    2174: 4020,   # macOS → PC/Mac
    2175: 4050,   # Smartphone → PC/Mobile-Other
    2176: 4000,   # Tablette → PC
    2177: 4000,   # Windows → PC

    # Jeu vidéo (2142)
    2159: 4000,   # Autre → PC
    2160: 4000,   # Linux → PC
    2161: 4020,   # macOS → PC/Mac
    2162: 1000,   # Microsoft → Console
    2163: 1000,   # Nintendo → Console
    2164: 4000,   # PC → PC
    2165: 1000,   # Sony → Console
    2166: 4050,   # Smartphone → PC/Mobile-Other
    2167: 4050,   # Tablette → PC/Mobile-Other

    # eBook (2140)
    2151: 7020,   # Audio → Books/Comics (audiobook)
    2152: 7000,   # Bds → Books
    2153: 7020,   # Comics → Books/Comics
    2154: 7000,   # Livres → Books
    2155: 7010,   # Manga → Books/Mags
    2156: 7030,   # Presse → Books/Technical

    # Emulation (2141)
    2157: 8000,   # Emulateurs → Other
    2158: 8000,   # Roms → Other

    # GPS (2143)
    2168: 8000,   # Applications → Other
    2169: 8000,   # Cartes → Other
    2170: 8000,   # Divers → Other

    # XXX (2188)
    2189: 6000,   # Film → XXX
    2190: 6000,   # Hentai → XXX
    2191: 6000,   # Image → XXX
}

# Fallback : catégorie parente YGG → Torznab
YGG_PARENT_TO_TORZNAB = {
    YGG_PARENT_FILM: 2000,
    YGG_PARENT_AUDIO: 3000,
    YGG_PARENT_APP: 4000,
    YGG_PARENT_JEU: 4000,
    YGG_PARENT_EBOOK: 7000,
    YGG_PARENT_EMULATION: 8000,
    YGG_PARENT_GPS: 8000,
    YGG_PARENT_XXX: 6000,
}

# Reverse mapping : Torznab → list[YGG sub-category]
TORZNAB_TO_YGG: dict[int, list[int]] = {}
for _ygg_id, _tz_id in YGG_TO_TORZNAB.items():
    TORZNAB_TO_YGG.setdefault(_tz_id, []).append(_ygg_id)


def ygg_to_torznab(ygg_cat_id: int) -> int:
    """Convertit un ID de sous-catégorie YGG en catégorie Torznab."""
    if ygg_cat_id in YGG_TO_TORZNAB:
        return YGG_TO_TORZNAB[ygg_cat_id]
    if ygg_cat_id in YGG_PARENT_TO_TORZNAB:
        return YGG_PARENT_TO_TORZNAB[ygg_cat_id]
    return 8000  # Other


def torznab_to_ygg(torznab_cat_id: int) -> list[int]:
    """Retourne la liste des sous-catégories YGG correspondant à un ID Torznab."""
    return TORZNAB_TO_YGG.get(torznab_cat_id, [])


def get_torznab_categories() -> list[dict]:
    """Retourne la liste des catégories Torznab supportées pour le XML caps."""
    categories = {
        2000: "Movies",
        2010: "Movies/Foreign",
        2030: "Movies/SD",
        2040: "Movies/HD",
        3000: "Audio",
        3010: "Audio/MP3",
        3030: "Audio/Audiobook",
        4000: "PC",
        4020: "PC/Mac",
        4050: "PC/Mobile-Other",
        5000: "TV",
        5040: "TV/HD",
        5070: "TV/Sport",
        6000: "XXX",
        7000: "Books",
        7010: "Books/Mags",
        7020: "Books/Comics",
        7030: "Books/Technical",
        8000: "Other",
        1000: "Console",
    }
    return [{"id": cid, "name": name} for cid, name in sorted(categories.items())]
