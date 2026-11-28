"""Fichero CAT del Catastro (descarga masiva alfanumérica).

Formato de ancho fijo: cada línea mide 1000 caracteres y cada dato ocupa
siempre las mismas posiciones. Codificación latin-1. Especificación:
https://www.catastro.hacienda.gob.es/documentos/formatos_intercambio/catastro_fin_cat_2006.pdf

Solo leemos el registro tipo 15 (uno por inmueble). Posiciones (1-based)
y longitud de los campos que usamos:

     1  2  tipo de registro ("15")
    26  3  código de municipio (DGC; València = 900)
    31 14  referencia catastral: parcela
    45  4  referencia catastral: número de inmueble (cargo)
    49  2  referencia catastral: caracteres de control
   196  5  código de vía (DGC)
   201  5  sigla de la vía (CL, AV, PZ...)
   206 25  nombre de la vía
   231  4  número de policía, con ceros a la izquierda
   235  1  letra del número (duplicado: 12B)
   246  4  bloque
   250  2  escalera
   252  3  planta
   255  3  puerta
   428  1  uso (V residencial, C comercial, A almacén/aparcamiento, M suelo...)
   442 10  superficie construida (m²)
"""

import gzip
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from vutvlc.normalize.address import normalize_campo, normalize_planta, normalize_puerta, normalize_sigla
from vutvlc.normalize.refcat import rc14

VALENCIA_DGC = "900"


@dataclass(frozen=True)
class CatastroInmueble:
    rc20: str
    rc14: str
    cod_via: str | None
    via_sigla: str | None
    via_nombre: str | None
    numero: str | None
    escalera: str | None
    planta: str | None
    puerta: str | None
    uso: str | None
    superficie: int | None


def _campo(linea: str, inicio: int, longitud: int) -> str:
    """Extrae un campo usando la posición 1-based de la especificación."""
    return linea[inicio - 1 : inicio - 1 + longitud].strip()


def _numero(linea: str) -> str | None:
    numero = _campo(linea, 231, 4)
    if not numero.isdigit() or int(numero) == 0:
        return None
    return f"{int(numero)}{_campo(linea, 235, 1)}"


def _inmueble(linea: str) -> CatastroInmueble:
    rc20 = _campo(linea, 31, 14) + _campo(linea, 45, 4) + _campo(linea, 49, 2)
    escalera, planta, puerta = _campo(linea, 250, 2), _campo(linea, 252, 3), _campo(linea, 255, 3)
    # En los solares, escalera/planta/puerta deletrean "SUELO" (S/UE/LO).
    if escalera + planta + puerta == "SUELO":
        escalera = planta = puerta = ""
    superficie = _campo(linea, 442, 10)
    sigla = _campo(linea, 201, 5)
    return CatastroInmueble(
        rc20=rc20,
        rc14=rc14(rc20),
        cod_via=_campo(linea, 196, 5) or None,
        via_sigla=normalize_sigla(sigla) if sigla else None,
        via_nombre=_campo(linea, 206, 25) or None,
        numero=_numero(linea),
        escalera=normalize_campo(escalera),
        planta=normalize_planta(planta),
        puerta=normalize_puerta(puerta),
        uso=_campo(linea, 428, 1) or None,
        superficie=int(superficie) if superficie.isdigit() else None,
    )


def parse_cat(path: Path, municipio_dgc: str = VALENCIA_DGC) -> Iterator[CatastroInmueble]:
    """Recorre los inmuebles (tipo 15) del municipio. Acepta .CAT o .CAT.gz.

    Es un generador: lee el fichero línea a línea sin cargarlo entero en
    memoria (el de València tiene 1,8 millones de líneas).
    """
    abrir = gzip.open if path.suffix == ".gz" else open
    with abrir(path, "rt", encoding="latin-1") as fichero:
        for linea in fichero:
            if linea.startswith("15") and linea[25:28] == municipio_dgc:
                yield _inmueble(linea)
