"""Registro de Turismo de la Comunitat Valenciana (RTCV): descarga, lectura y validación.

Los datos se publican a diario en el portal de datos abiertos de la
Generalitat, que es un CKAN: primero se pide la ficha del dataset
(``package_show``) para saber la URL y la fecha del CSV, y luego se descarga.
"""

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime

import httpx

from vutvlc.normalize.refcat import clean_rc

CKAN_API = "https://dadesobertes.gva.es/api/3/action"
RTCV_DATASETS: list[str] = ["tur-gestur-vt"]

VALENCIA_PROVINCIA = "46"
VALENCIA_MUNICIPIO = "250"
UMBRAL_MINIMO = 0.9  # una descarga con menos del 90 % de filas se rechaza

COLUMNAS_OBLIGATORIAS = {"signatura", "direccion", "cod_provincia", "cod_municipio", "ref_catastral"}

TIMEOUT = httpx.Timeout(30.0, read=180.0)


class RtcvFormatError(ValueError):
    """El CSV no tiene el formato esperado (p. ej. faltan columnas)."""


@dataclass(frozen=True)
class ResourceMeta:
    dataset: str
    url: str
    last_modified: str


@dataclass(frozen=True)
class RtcvRow:
    signatura: str
    ref_catastral: str | None
    direccion: str
    cp: str | None
    cod_provincia: str
    cod_municipio: str
    municipio: str | None
    nombre: str | None
    web: str | None
    plazas_totales: int | None
    dormitorios: int | None
    superficie: float | None
    rural: bool
    estudio: bool
    fecha_alta: date | None


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    motivo: str | None
    filas_total: int
    filas_valencia: int


def fetch_metadata(client: httpx.Client, dataset: str) -> ResourceMeta:
    """Pide la ficha del dataset a CKAN y devuelve el primer recurso CSV."""
    respuesta = client.get(f"{CKAN_API}/package_show", params={"id": dataset}, timeout=TIMEOUT)
    respuesta.raise_for_status()
    for recurso in respuesta.json()["result"]["resources"]:
        if recurso.get("format", "").upper() == "CSV":
            return ResourceMeta(dataset, recurso["url"], recurso.get("last_modified") or "")
    raise RtcvFormatError(f"El dataset {dataset} no tiene ningún recurso CSV")


def download(client: httpx.Client, url: str) -> bytes:
    respuesta = client.get(url, timeout=TIMEOUT, follow_redirects=True)
    respuesta.raise_for_status()
    return respuesta.content


def _texto(valor: str | None) -> str | None:
    valor = (valor or "").strip()
    return valor or None


def _entero(valor: str | None) -> int | None:
    valor = _texto(valor)
    return int(float(valor)) if valor else None


def _decimal(valor: str | None) -> float | None:
    """Lee "132.00", ".99" o "1.330.00".

    En el CSV real el último punto es el decimal y los anteriores son
    separadores de miles.
    """
    valor = _texto(valor)
    if not valor:
        return None
    entero, _, decimales = valor.replace(",", ".").rpartition(".")
    return float(f"{entero.replace('.', '') or 0}.{decimales}")


def _fecha(valor: str | None) -> date | None:
    valor = _texto(valor)
    return datetime.strptime(valor, "%d/%m/%Y").date() if valor else None


def parse_rtcv_csv(data: bytes) -> list[RtcvRow]:
    """Lee el CSV por nombre de columna, así da igual el orden o un BOM inicial."""
    # "utf-8-sig" quita el BOM (un carácter invisible que algunos programas
    # ponen al principio de los ficheros UTF-8) si lo hay.
    lector = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter=";")
    faltan = COLUMNAS_OBLIGATORIAS - set(lector.fieldnames or [])
    if faltan:
        raise RtcvFormatError(f"Faltan columnas en el CSV: {', '.join(sorted(faltan))}")

    return [
        RtcvRow(
            signatura=fila["signatura"].strip(),
            ref_catastral=clean_rc(fila["ref_catastral"]),
            direccion=fila["direccion"].strip(),
            cp=_texto(fila.get("cp")),
            cod_provincia=fila["cod_provincia"].strip(),
            cod_municipio=fila["cod_municipio"].strip(),
            municipio=_texto(fila.get("municipio")),
            nombre=_texto(fila.get("nombre")),
            web=_texto(fila.get("web")),
            plazas_totales=_entero(fila.get("plazas_totales")),
            dormitorios=_entero(fila.get("dormit_totales")),
            superficie=_decimal(fila.get("superficie")),
            rural=_texto(fila.get("rural")) == "S",
            estudio=_texto(fila.get("estudio")) == "S",
            fecha_alta=_fecha(fila.get("fecha_alta")),
        )
        for fila in lector
    ]


def es_valencia(fila: RtcvRow) -> bool:
    return fila.cod_provincia == VALENCIA_PROVINCIA and fila.cod_municipio == VALENCIA_MUNICIPIO


def validate(rows: list[RtcvRow], prev_total: int | None, prev_valencia: int | None) -> ValidationResult:
    """Rechaza una descarga sospechosa comparándola con la última buena.

    Si el fichero llega truncado o vacío, darlo por bueno marcaría miles de
    bajas falsas. Por eso exigimos al menos el 90 % de las filas de la
    última ingesta correcta, en total y en València.
    """
    total = len(rows)
    valencia = sum(1 for fila in rows if es_valencia(fila))

    def resultado(motivo: str | None) -> ValidationResult:
        return ValidationResult(motivo is None, motivo, total, valencia)

    if total == 0:
        return resultado("El CSV no tiene filas")
    if prev_total and total < UMBRAL_MINIMO * prev_total:
        return resultado(f"Filas totales {total} < 90% de la última ingesta correcta ({prev_total})")
    if prev_valencia and valencia < UMBRAL_MINIMO * prev_valencia:
        return resultado(f"Filas de València {valencia} < 90% de la última ingesta correcta ({prev_valencia})")
    return resultado(None)
