"""Consulta de un edificio o inmueble: qué consta en el registro para cada piso.

Para cada piso del Catastro se buscan sus inscripciones en el RTCV, de la
forma más segura a la menos segura:
1. por referencia catastral (de la GVA: "exacta_rc"; puesta por nosotros
   cruzando direcciones: "por_direccion");
2. por planta y puerta dentro del edificio, si solo hay un piso posible
   ("por_direccion");
3. si no se puede saber el piso, la inscripción va a ``sin_piso``
   ("registro sin piso concreto en este edificio").
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import psycopg

from vutvlc.normalize.refcat import rc14 as rc14_de

Estado = Literal["registrada", "baja", "no_consta"]
Coincidencia = Literal["exacta_rc", "por_direccion", "parcial"]


@dataclass(frozen=True)
class Registro:
    signatura: str
    estado: Literal["alta", "baja"]
    fecha_alta: date | None
    fecha_baja: date | None
    fecha_baja_precision: str | None
    plazas_totales: int | None


@dataclass
class UnitResult:
    rc20: str | None
    planta: str | None
    puerta: str | None
    escalera: str | None
    estado: Estado = "no_consta"
    coincidencia: Coincidencia | None = None
    registros: list[Registro] = field(default_factory=list)


@dataclass
class BuildingResult:
    rc14: str | None
    direccion: str
    unidades: list[UnitResult]
    sin_piso: list[Registro]
    n_registradas: int
    n_bajas: int
    clave_portal: str | None = None  # solo para edificios que no están en el Catastro


_COLUMNAS_VIVIENDA = (
    "signatura, estado, fecha_alta, fecha_baja, fecha_baja_precision, plazas_totales,"
    " ref_catastral, rc_valida, rc_origen, escalera, planta, puerta, direccion_raw"
)


def _registro(v: dict) -> Registro:
    return Registro(v["signatura"], v["estado"], v["fecha_alta"], v["fecha_baja"],
                    v["fecha_baja_precision"], v["plazas_totales"])


def _filas(cursor) -> list[dict]:
    nombres = [c.name for c in cursor.description]
    return [dict(zip(nombres, fila)) for fila in cursor.fetchall()]


def _asignar(unidad: UnitResult, v: dict, coincidencia: Coincidencia) -> None:
    unidad.registros.append(_registro(v))
    # Si hay varias inscripciones, la coincidencia más segura manda.
    if unidad.coincidencia != "exacta_rc":
        unidad.coincidencia = coincidencia


def _compatible(unidad: UnitResult, v: dict) -> bool:
    misma_escalera = v["escalera"] is None or unidad.escalera is None or unidad.escalera == v["escalera"]
    return unidad.planta == v["planta"] and unidad.puerta == v["puerta"] and misma_escalera


def _orden(unidad: UnitResult):
    return (unidad.escalera or "", unidad.planta or "", unidad.puerta or "", unidad.rc20 or "")


def _resultado(rc14, direccion, inmuebles, viviendas, clave_portal=None) -> BuildingResult:
    unidades = {i["rc20"]: UnitResult(i["rc20"], i["planta"], i["puerta"], i["escalera"]) for i in inmuebles}
    del_catastro = list(unidades.values())
    sin_catastro: dict[tuple, UnitResult] = {}
    sin_piso = []

    for v in viviendas:
        ref = v["ref_catastral"] if v["rc_valida"] else None
        if ref:
            if ref not in unidades:  # la GVA da una referencia que el Catastro no trae
                unidades[ref] = UnitResult(ref, v["planta"], v["puerta"], v["escalera"])
            _asignar(unidades[ref], v, "exacta_rc" if v["rc_origen"] == "gva" else "por_direccion")
        elif v["planta"] is None or v["puerta"] is None:
            sin_piso.append(_registro(v))
        elif not del_catastro and clave_portal:
            # Edificio que no está en el Catastro: cada piso del registro es una unidad.
            clave = (v["escalera"], v["planta"], v["puerta"])
            sin_catastro.setdefault(clave, UnitResult(None, v["planta"], v["puerta"], v["escalera"]))
            _asignar(sin_catastro[clave], v, "por_direccion")
        else:
            candidatos = [u for u in del_catastro if _compatible(u, v)]
            if len(candidatos) == 1:
                _asignar(candidatos[0], v, "por_direccion")
            else:  # ninguno o varios pisos posibles: no adivinamos
                sin_piso.append(_registro(v))

    todas = sorted([*unidades.values(), *sin_catastro.values()], key=_orden)
    for unidad in todas:
        estados = {r.estado for r in unidad.registros}
        unidad.estado = "registrada" if "alta" in estados else "baja" if estados else "no_consta"

    return BuildingResult(
        rc14=rc14,
        direccion=direccion,
        unidades=todas,
        sin_piso=sin_piso,
        n_registradas=sum(1 for v in viviendas if v["estado"] == "alta"),
        n_bajas=sum(1 for v in viviendas if v["estado"] == "baja"),
        clave_portal=clave_portal,
    )


def building(conn: psycopg.Connection, rc14: str) -> BuildingResult | None:
    """Todos los pisos de un edificio (rc14) y lo que consta de cada uno."""
    inmuebles = _filas(conn.execute(
        "SELECT rc20, escalera, planta, puerta, via_sigla, via_nombre, numero"
        " FROM catastro_inmueble WHERE rc14 = %s ORDER BY rc20",
        (rc14,),
    ))
    viviendas = _filas(conn.execute(
        f"SELECT {_COLUMNAS_VIVIENDA} FROM vivienda_turistica WHERE rc14 = %s ORDER BY signatura",
        (rc14,),
    ))
    if not inmuebles and not viviendas:
        return None

    if inmuebles:
        primero = inmuebles[0]
        direccion = " ".join(p for p in (primero["via_sigla"], primero["via_nombre"], primero["numero"]) if p)
    else:
        direccion = viviendas[0]["direccion_raw"]
    return _resultado(rc14, direccion, inmuebles, viviendas)


def unit(conn: psycopg.Connection, rc20: str) -> UnitResult | None:
    """Un inmueble concreto (rc20)."""
    resultado = building(conn, rc14_de(rc20))
    if resultado is None:
        return None
    return next((u for u in resultado.unidades if u.rc20 == rc20), None)


def portal(conn: psycopg.Connection, clave_portal: str) -> BuildingResult | None:
    """Viviendas de un portal que no está identificado en el Catastro.

    ``clave_portal`` es la de las sugerencias del autocompletado sin rc14.
    Solo se conocen los pisos que aparecen en el registro, no el resto.
    """
    viviendas = _filas(conn.execute(
        f"SELECT {', '.join('v.' + c.strip() for c in _COLUMNAS_VIVIENDA.split(','))}"
        " FROM vivienda_turistica v JOIN direccion_busqueda d ON d.signatura = v.signatura"
        " WHERE d.origen = 'rtcv' AND d.clave_portal = %s AND v.rc14 IS NULL"
        " ORDER BY v.signatura",
        (clave_portal,),
    ))
    if not viviendas:
        return None
    return _resultado(None, clave_portal, [], viviendas, clave_portal=clave_portal)
