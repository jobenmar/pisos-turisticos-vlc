"""Normalización y análisis de direcciones.

Las direcciones del RTCV siguen más o menos el estilo del Catastro, pero con
variantes: "CL CUENCA, 51, Pl:00 Pt:01", "C LIRIO, 32 Bl:A Pl:B Pt:4",
"PZ SAINETERO ARNICHES 3 ESC: 1 PL: BJ PTA: 4"... Aquí las llevamos todas
a una forma común para poder cruzarlas con el Catastro y buscarlas.
"""

import re
import unicodedata
from dataclasses import dataclass

# Sinónimos (castellano y valenciano) hacia la sigla de vía del Catastro.
SIGLAS = {
    "CALLE": "CL", "C": "CL", "CARRER": "CL",
    "AVENIDA": "AV", "AVINGUDA": "AV", "AVDA": "AV", "AVD": "AV",
    "PLAZA": "PZ", "PLACA": "PZ", "PL": "PZ",
    "PASEO": "PS", "PASSEIG": "PS",
    "GRAN VIA": "GV",
    "CAMINO": "CM", "CAMI": "CM",
    "PASAJE": "PJ", "PASSATGE": "PJ",
    "CARRETERA": "CR",
    "BARRIO": "BR",
}

# Valores que el RTCV usa para "sin dato" en escalera, planta o puerta.
SIN_DATO = {"", "OD", "OS", "T"}
PLANTA_BAJA = {"BJ", "B0", "BO", "B", "00", "0"}

# Etiquetas de bloque, escalera, planta y puerta: "Pl:00", "PL: BJ", "PTA: 4"...
_ETIQUETA = re.compile(r"\b(BL|ESC|ES|PTA|PT|PL)\s*:\s*(\S+)", re.IGNORECASE)
_CAMPO = {"BL": "bloque", "ES": "escalera", "ESC": "escalera", "PL": "planta", "PT": "puerta", "PTA": "puerta"}

# Sigla + vía + número. La vía es lo más corto posible hasta el primer
# número suelto ("51", "1A"), con o sin coma delante.
_DIRECCION = re.compile(r"^(?P<sigla>\S+)\s+(?P<via>.+?)[\s,]+(?P<numero>\d+[A-Z]?)(?=[\s,]|$)(?P<resto>.*)$")


def normalize_text(s: str) -> str:
    """Mayúsculas, sin tildes ni signos y con espacios simples."""
    # NFKD separa cada letra de su tilde ("Á" → "A" + "´"); luego quitamos
    # las marcas. Así Ñ → N, Ç → C, À → A.
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)
    )
    solo_alfanumerico = re.sub(r"[^0-9A-Z]+", " ", sin_tildes.upper())
    return solo_alfanumerico.strip()


def normalize_sigla(s: str) -> str:
    """Lleva una sigla o tipo de vía a la sigla del Catastro (CL, AV, PZ...)."""
    texto = normalize_text(s)
    return SIGLAS.get(texto, texto)


def normalize_campo(s: str | None) -> str | None:
    """Bloque o escalera: texto normalizado, o None si es "sin dato" (T, OD, OS)."""
    texto = normalize_text(s or "")
    return None if texto in SIN_DATO else texto


def normalize_planta(s: str | None) -> str | None:
    texto = normalize_campo(s)
    if texto is None:
        return None
    if texto in PLANTA_BAJA:
        return "00"
    if texto.isdigit():
        return texto.zfill(2)
    return texto


def normalize_puerta(s: str | None) -> str | None:
    """Puertas numéricas con al menos dos dígitos, como el Catastro ("6" → "06").

    Ojo: una puerta "B" es la puerta B, no un bajo; por eso aquí no se usa
    PLANTA_BAJA.
    """
    texto = normalize_campo(s)
    if texto is not None and texto.isdigit():
        return texto.zfill(2)
    return texto


@dataclass(frozen=True)
class ParsedAddress:
    sigla: str | None
    via: str
    via_norm: str
    numero: str | None
    bloque: str | None
    escalera: str | None
    planta: str | None
    puerta: str | None
    resto: str | None


def parse_rtcv_address(raw: str) -> ParsedAddress:
    """Separa una dirección del RTCV en sus partes."""
    texto = raw.strip()
    m = _DIRECCION.match(texto.upper())
    if not m:
        # Sin número reconocible: lo guardamos todo como vía.
        return ParsedAddress(None, texto, normalize_text(texto), None, None, None, None, None, None)

    campos = {"bloque": None, "escalera": None, "planta": None, "puerta": None}
    for etiqueta, valor in _ETIQUETA.findall(m["resto"]):
        campos[_CAMPO[etiqueta.upper()]] = valor
    resto = _ETIQUETA.sub(" ", m["resto"]).strip(" ,") or None
    if resto:
        resto = re.sub(r"\s+", " ", resto)

    via = m["via"].strip(" ,")
    return ParsedAddress(
        sigla=normalize_sigla(m["sigla"]),
        via=via,
        via_norm=normalize_text(via),
        numero=m["numero"],
        bloque=normalize_campo(campos["bloque"]),
        escalera=normalize_campo(campos["escalera"]),
        planta=normalize_planta(campos["planta"]),
        puerta=normalize_puerta(campos["puerta"]),
        resto=resto,
    )
