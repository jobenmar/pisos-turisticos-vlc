"""Histórico congelado del RTCV (enero de 2025).

Dataset ``dades-turisme-habitatges-comunitat-valenciana-2025``, recurso
``listaviviendas_19600101.csv``: todas las inscripciones desde que existe el
registro, con su estado y su fecha de baja. Está en latin-1 y usa la
signatura antigua (``VT-52177V``).
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

HISTORICO_URL = (
    "https://dadesobertes.gva.es/dataset/8a1c4fa3-4696-4b3b-8a1a-6bff038abf0c/resource/"
    "9f3d18dc-3150-4075-8dd4-4f96d5dd1868/download/listaviviendas_19600101.csv"
)

_SIGNATURA_ANTIGUA = re.compile(r"^VT-(\d+)([A-Z]+)$")

# Sufijo antiguo → sufijo nuevo. La serie BM (oficina de Benidorm) se
# integró en la serie A: sus números no se solapan con los de A y, con el
# mismo número, la dirección coincide como en el resto de series.
SUFIJOS = {"V": "V", "A": "A", "CS": "CS", "BM": "A"}


@dataclass(frozen=True)
class HistRow:
    signatura_num: int
    signatura_antigua: str
    signatura_nueva: str | None  # None para bloques y conjuntos (BL...)
    tipo: str
    estado: Literal["ALTA", "BAJA"]
    direccion: str
    tipo_via: str | None
    via: str | None
    numero: str | None
    bloque: str | None
    escalera: str | None
    piso: str | None
    puerta: str | None
    cp: str | None
    cod_provincia: str
    cod_municipio: str
    municipio: str | None
    nombre: str | None
    plazas: int | None
    fecha_alta: date | None
    fecha_baja: date | None


def nueva_signatura(antigua: str) -> str | None:
    """"VT-52177V" → "CV-VUT0052177-V". None si no es una vivienda suelta."""
    m = _SIGNATURA_ANTIGUA.match(antigua.strip())
    if not m or m[2] not in SUFIJOS:
        return None
    return f"CV-VUT{int(m[1]):07d}-{SUFIJOS[m[2]]}"


def _texto(valor: str | None) -> str | None:
    valor = (valor or "").strip()
    return valor or None


def _fecha(valor: str | None) -> date | None:
    valor = _texto(valor)
    return datetime.strptime(valor, "%d/%m/%Y").date() if valor else None


def parse_historico_csv(data: bytes) -> list[HistRow]:
    lector = csv.DictReader(io.StringIO(data.decode("latin-1")), delimiter=";")
    filas = []
    for fila in lector:
        antigua = fila["Signatura"].strip()
        plazas = _texto(fila.get("Plazas"))
        filas.append(
            HistRow(
                signatura_num=int(re.sub(r"\D", "", antigua) or 0),
                signatura_antigua=antigua,
                signatura_nueva=nueva_signatura(antigua),
                tipo=fila["Tipo"].strip(),
                estado=fila["Estado"].strip(),
                direccion=fila["Dirección"].strip(),
                tipo_via=_texto(fila.get("Tipo Via")),
                via=_texto(fila.get("Via")),
                numero=_texto(fila.get("Número")),
                bloque=_texto(fila.get("Bloque")),
                escalera=_texto(fila.get("Escalera")),
                piso=_texto(fila.get("Piso")),
                puerta=_texto(fila.get("Puerta")),
                cp=_texto(fila.get("C.P.")),
                cod_provincia=fila["Cod. Provincia"].strip(),
                cod_municipio=fila["Cod. Municipio"].strip(),
                municipio=_texto(fila.get("Municipio")),
                nombre=_texto(fila.get("Nombre")),
                plazas=int(plazas) if plazas and plazas.isdigit() else None,
                fecha_alta=_fecha(fila.get("Fecha alta")),
                fecha_baja=_fecha(fila.get("Fecha baja")),
            )
        )
    return filas
