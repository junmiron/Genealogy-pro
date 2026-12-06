"""Local-first genealogical gazetteer and coordinate resolver.

Resolves place strings from historical records and GEDCOM exports (e.g.
"Dryszczów, Podhajce, Tarnopolskie, Polonia", "Albox, Almeria, España",
"Resistencia, Chaco, Argentina") to geographic coordinates (lat/lng) and country codes
completely offline without external network dependencies.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class GeoCoordinate:
    """Geographic point with decimal latitude and longitude."""

    latitude: float
    longitude: float
    canonical_name: str
    country_code: str
    region: str | None = None


def fold_text(text: str) -> str:
    """Normalize text: strip accents, lower-case, remove punctuation."""
    norm = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in norm if not unicodedata.combining(c))
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", stripped).lower()
    return " ".join(cleaned.split())


#: Built-in genealogical gazetteer covering primary migration corridors, ports, and provinces
GENEALOGICAL_GAZETTEER: Final[dict[str, GeoCoordinate]] = {
    # --- Argentina ---
    "resistencia": GeoCoordinate(-27.4514, -58.9867, "Resistencia, Chaco", "AR", "Chaco"),
    "chaco": GeoCoordinate(-26.5000, -60.5000, "Provincia del Chaco", "AR", "Chaco"),
    "la tambora": GeoCoordinate(-27.2000, -59.3000, "La Tambora, Chaco", "AR", "Chaco"),
    "curuzu cuatia": GeoCoordinate(
        -29.7917, -58.0547, "Curuzú Cuatiá, Corrientes", "AR", "Corrientes"
    ),
    "corrientes": GeoCoordinate(-27.4692, -58.8306, "Corrientes", "AR", "Corrientes"),
    "buenos aires": GeoCoordinate(-34.6037, -58.3816, "Buenos Aires", "AR", "Buenos Aires"),
    "capital federal": GeoCoordinate(-34.6037, -58.3816, "Buenos Aires", "AR", "Buenos Aires"),
    "rosario": GeoCoordinate(-32.9468, -60.6393, "Rosario, Santa Fe", "AR", "Santa Fe"),
    "santa fe": GeoCoordinate(-31.6333, -60.7000, "Santa Fe", "AR", "Santa Fe"),
    "cordoba": GeoCoordinate(-31.4201, -64.1888, "Córdoba", "AR", "Córdoba"),
    "mendoza": GeoCoordinate(-32.8895, -68.8458, "Mendoza", "AR", "Mendoza"),
    "tucuman": GeoCoordinate(-26.8083, -65.2176, "San Miguel de Tucumán", "AR", "Tucumán"),
    "salta": GeoCoordinate(-24.7821, -65.4232, "Salta", "AR", "Salta"),
    "entre rios": GeoCoordinate(-32.0000, -59.0000, "Entre Ríos", "AR", "Entre Ríos"),
    "parana": GeoCoordinate(-31.7333, -60.5333, "Paraná, Entre Ríos", "AR", "Entre Ríos"),
    "posadas": GeoCoordinate(-27.3621, -55.8961, "Posadas, Misiones", "AR", "Misiones"),
    "misiones": GeoCoordinate(-27.0000, -55.0000, "Misiones", "AR", "Misiones"),
    "argentina": GeoCoordinate(-34.6037, -58.3816, "Argentina", "AR"),
    # --- Spain (España) ---
    "albox": GeoCoordinate(37.3897, -2.1469, "Albox, Almería", "ES", "Andalucía"),
    "almeria": GeoCoordinate(36.8381, -2.4597, "Almería", "ES", "Andalucía"),
    "cambados": GeoCoordinate(42.5150, -8.8140, "Cambados, Pontevedra", "ES", "Galicia"),
    "ribeira": GeoCoordinate(42.5539, -8.9931, "Ribeira, A Coruña", "ES", "Galicia"),
    "pontevedra": GeoCoordinate(42.4310, -8.6444, "Pontevedra", "ES", "Galicia"),
    "a coruna": GeoCoordinate(43.3623, -8.4115, "A Coruña", "ES", "Galicia"),
    "coruna": GeoCoordinate(43.3623, -8.4115, "A Coruña", "ES", "Galicia"),
    "vigo": GeoCoordinate(42.2406, -8.7207, "Vigo, Pontevedra", "ES", "Galicia"),
    "ourense": GeoCoordinate(42.3358, -7.8639, "Ourense", "ES", "Galicia"),
    "lugo": GeoCoordinate(43.0097, -7.5568, "Lugo", "ES", "Galicia"),
    "galicia": GeoCoordinate(42.7551, -7.8662, "Galicia", "ES", "Galicia"),
    "madrid": GeoCoordinate(40.4168, -3.7038, "Madrid", "ES", "Madrid"),
    "barcelona": GeoCoordinate(41.3851, 2.1734, "Barcelona", "ES", "Catalunya"),
    "valencia": GeoCoordinate(39.4699, -0.3763, "Valencia", "ES", "Comunitat Valenciana"),
    "sevilla": GeoCoordinate(37.3891, -5.9845, "Sevilla", "ES", "Andalucía"),
    "bilbao": GeoCoordinate(43.2630, -2.9350, "Bilbao, Bizkaia", "ES", "País Vasco"),
    "cadiz": GeoCoordinate(36.5271, -6.2886, "Cádiz (Puerto de Indias)", "ES", "Andalucía"),
    "espana": GeoCoordinate(40.4168, -3.7038, "España", "ES"),
    "spain": GeoCoordinate(40.4168, -3.7038, "España", "ES"),
    # --- Poland & Historic Galicia (Polonia / Galicja Wschodnia) ---
    "dryszczow": GeoCoordinate(
        49.2700, 25.1300, "Dryszczów (Drishchiv / Brzeżany)", "PL", "Tarnopolskie"
    ),
    "podhajce": GeoCoordinate(49.2725, 25.1328, "Podhajce (Pidhaitsi)", "PL", "Tarnopolskie"),
    "brzezany": GeoCoordinate(49.4450, 24.9350, "Brzeżany (Berezhany)", "PL", "Tarnopolskie"),
    "tarnopol": GeoCoordinate(49.5535, 25.5922, "Tarnopol (Ternopil)", "PL", "Tarnopolskie"),
    "tarnopolskie": GeoCoordinate(
        49.5535, 25.5922, "Województwo Tarnopolskie", "PL", "Tarnopolskie"
    ),
    "lwow": GeoCoordinate(49.8397, 24.0297, "Lwów (Lviv / Lemberg)", "PL", "Lwowskie"),
    "krakow": GeoCoordinate(50.0647, 19.9450, "Kraków", "PL", "Małopolskie"),
    "warszawa": GeoCoordinate(52.2297, 21.0122, "Warszawa", "PL", "Mazowieckie"),
    "warsaw": GeoCoordinate(52.2297, 21.0122, "Warszawa", "PL", "Mazowieckie"),
    "poznan": GeoCoordinate(52.4064, 16.9252, "Poznań", "PL", "Wielkopolskie"),
    "gdansk": GeoCoordinate(54.3520, 18.6466, "Gdańsk (Danzig Port)", "PL", "Pomorskie"),
    "wroclaw": GeoCoordinate(51.1079, 17.0385, "Wrocław (Breslau)", "PL", "Dolnośląskie"),
    "lodz": GeoCoordinate(51.7592, 19.4560, "Łódź", "PL", "Łódzkie"),
    "bialystok": GeoCoordinate(53.1325, 23.1688, "Białystok", "PL", "Podlaskie"),
    "lublin": GeoCoordinate(51.2465, 22.5684, "Lublin", "PL", "Lubelskie"),
    "polonia": GeoCoordinate(52.2297, 21.0122, "Polska (Polonia)", "PL"),
    "poland": GeoCoordinate(52.2297, 21.0122, "Polska (Polonia)", "PL"),
    "polska": GeoCoordinate(52.2297, 21.0122, "Polska (Polonia)", "PL"),
    # --- Italy (Italia) ---
    "genova": GeoCoordinate(44.4056, 8.9463, "Genova (Porto d'Emigrazione)", "IT", "Liguria"),
    "genoa": GeoCoordinate(44.4056, 8.9463, "Genova", "IT", "Liguria"),
    "napoli": GeoCoordinate(40.8518, 14.2681, "Napoli", "IT", "Campania"),
    "naples": GeoCoordinate(40.8518, 14.2681, "Napoli", "IT", "Campania"),
    "palermo": GeoCoordinate(38.1157, 13.3615, "Palermo", "IT", "Sicilia"),
    "sicilia": GeoCoordinate(37.5990, 14.0154, "Sicilia", "IT", "Sicilia"),
    "roma": GeoCoordinate(41.9028, 12.4964, "Roma", "IT", "Lazio"),
    "rome": GeoCoordinate(41.9028, 12.4964, "Roma", "IT", "Lazio"),
    "milano": GeoCoordinate(45.4642, 9.1900, "Milano", "IT", "Lombardia"),
    "torino": GeoCoordinate(45.0703, 7.6869, "Torino", "IT", "Piemonte"),
    "venezia": GeoCoordinate(45.4408, 12.3155, "Venezia", "IT", "Veneto"),
    "venice": GeoCoordinate(45.4408, 12.3155, "Venezia", "IT", "Veneto"),
    "calabria": GeoCoordinate(39.0000, 16.5000, "Calabria", "IT", "Calabria"),
    "salerno": GeoCoordinate(40.6824, 14.7681, "Salerno", "IT", "Campania"),
    "cosenza": GeoCoordinate(39.3039, 16.2519, "Cosenza", "IT", "Calabria"),
    "lucca": GeoCoordinate(43.8429, 10.5027, "Lucca, Toscana", "IT", "Toscana"),
    "italia": GeoCoordinate(41.9028, 12.4964, "Italia", "IT"),
    "italy": GeoCoordinate(41.9028, 12.4964, "Italia", "IT"),
    # --- United States (EE.UU.) ---
    "new york": GeoCoordinate(40.7128, -74.0060, "New York", "US", "NY"),
    "ellis island": GeoCoordinate(40.6995, -74.0397, "Ellis Island Port of Entry", "US", "NY"),
    "chicago": GeoCoordinate(41.8781, -87.6298, "Chicago", "US", "IL"),
    "boston": GeoCoordinate(42.3601, -71.0589, "Boston", "US", "MA"),
    "philadelphia": GeoCoordinate(39.9526, -75.1652, "Philadelphia", "US", "PA"),
    "san francisco": GeoCoordinate(37.7749, -122.4194, "San Francisco", "US", "CA"),
    "los angeles": GeoCoordinate(34.0522, -118.2437, "Los Angeles", "US", "CA"),
    "united states": GeoCoordinate(37.0902, -95.7129, "United States", "US"),
    "eeuu": GeoCoordinate(37.0902, -95.7129, "Estados Unidos", "US"),
    "usa": GeoCoordinate(37.0902, -95.7129, "United States", "US"),
    # --- Other European Emigration Ports & Origins ---
    "hamburg": GeoCoordinate(53.5511, 9.9937, "Hamburg (Auswandererhafen)", "DE", "Hamburg"),
    "bremen": GeoCoordinate(53.0793, 8.8017, "Bremen / Bremerhaven", "DE", "Bremen"),
    "bremerhaven": GeoCoordinate(53.5417, 8.5833, "Bremerhaven", "DE", "Bremen"),
    "le havre": GeoCoordinate(49.4944, 0.1079, "Le Havre Port", "FR", "Normandie"),
    "liverpool": GeoCoordinate(53.4084, -2.9916, "Liverpool Port", "GB", "England"),
    "southampton": GeoCoordinate(50.9097, -1.4044, "Southampton", "GB", "England"),
    "cherbourg": GeoCoordinate(49.6337, -1.6221, "Cherbourg Port", "FR", "Normandie"),
    "antwerpen": GeoCoordinate(51.2194, 4.4025, "Antwerpen (Red Star Line)", "BE", "Flanders"),
    "rotterdam": GeoCoordinate(
        51.9244, 4.4777, "Rotterdam (Holland-America Line)", "NL", "South Holland"
    ),
    "ukraine": GeoCoordinate(49.0000, 31.0000, "Ucrania", "UA"),
    "ucrania": GeoCoordinate(49.0000, 31.0000, "Ucrania", "UA"),
    "germany": GeoCoordinate(51.1657, 10.4515, "Alemania", "DE"),
    "alemania": GeoCoordinate(51.1657, 10.4515, "Alemania", "DE"),
    "france": GeoCoordinate(46.2276, 2.2137, "Francia", "FR"),
    "francia": GeoCoordinate(46.2276, 2.2137, "Francia", "FR"),
    "uruguay": GeoCoordinate(-34.9011, -56.1645, "Montevideo, Uruguay", "UY"),
    "montevideo": GeoCoordinate(-34.9011, -56.1645, "Montevideo", "UY"),
    "brasil": GeoCoordinate(-14.2350, -51.9253, "Brasil", "BR"),
    "brazil": GeoCoordinate(-14.2350, -51.9253, "Brasil", "BR"),
    "sao paulo": GeoCoordinate(-23.5505, -46.6333, "São Paulo", "BR", "SP"),
}


COUNTRY_KEYS: Final[frozenset[str]] = frozenset(
    {
        "argentina",
        "espana",
        "spain",
        "polonia",
        "poland",
        "polska",
        "italia",
        "italy",
        "united states",
        "eeuu",
        "usa",
        "ukraine",
        "ucrania",
        "germany",
        "alemania",
        "france",
        "francia",
        "uruguay",
        "brasil",
        "brazil",
    }
)


def _match_specific(folded: str, parts: list[str]) -> GeoCoordinate | None:
    """Attempt to match a specific city or province before falling back to country."""
    if folded in GENEALOGICAL_GAZETTEER and folded not in COUNTRY_KEYS:
        return GENEALOGICAL_GAZETTEER[folded]

    for part in parts:
        if part in GENEALOGICAL_GAZETTEER and part not in COUNTRY_KEYS:
            return GENEALOGICAL_GAZETTEER[part]
        for key in sorted(GENEALOGICAL_GAZETTEER.keys(), key=len, reverse=True):
            if key not in COUNTRY_KEYS and re.search(r"\b" + re.escape(key) + r"\b", part):
                return GENEALOGICAL_GAZETTEER[key]

    for key in sorted(GENEALOGICAL_GAZETTEER.keys(), key=len, reverse=True):
        if key not in COUNTRY_KEYS and re.search(r"\b" + re.escape(key) + r"\b", folded):
            return GENEALOGICAL_GAZETTEER[key]

    return None


def _match_country(folded: str, parts: list[str]) -> GeoCoordinate | None:
    """Fallback resolution to broad country centroids."""
    for part in reversed(parts):
        if part in COUNTRY_KEYS:
            return GENEALOGICAL_GAZETTEER[part]
    for key in COUNTRY_KEYS:
        if re.search(r"\b" + re.escape(key) + r"\b", folded):
            return GENEALOGICAL_GAZETTEER[key]
    return None


def geocode_place(place_text: str | None) -> GeoCoordinate | None:
    """Resolve a raw genealogical place string to its geographic coordinate."""
    if not place_text:
        return None

    folded = fold_text(place_text)
    if not folded:
        return None

    parts = [fold_text(p) for p in re.split(r"[,;>/()]", place_text) if fold_text(p)]
    return _match_specific(folded, parts) or _match_country(folded, parts)
