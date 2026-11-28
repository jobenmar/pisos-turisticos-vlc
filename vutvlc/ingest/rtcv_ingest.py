"""Ingesta diaria del RTCV: altas, bajas, reactivaciones e historial.

El CSV de la Generalitat solo trae las viviendas en alta. Las bajas no se
publican: las deducimos comparando con lo que ya teníamos. Una vivienda que
estaba en alta y hoy no aparece se marca como dada de baja hoy.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb

from vutvlc.normalize.address import parse_rtcv_address
from vutvlc.normalize.refcat import is_valid_rc, rc14
from vutvlc.sources.rtcv import ResourceMeta, RtcvRow, validate

# Campos de la referencia catastral que la Task 6 puede rellenar cruzando
# por dirección; no deben pisarse si la GVA sigue sin publicar referencia.
CAMPOS_RC = ("ref_catastral", "rc14", "rc_valida", "rc_origen")


@dataclass(frozen=True)
class IngestResult:
    resultado: Literal["ok", "abortada", "sin_cambios"]
    altas: int = 0
    bajas: int = 0
    reactivaciones: int = 0
    cambios: int = 0
    motivo: str | None = None


def signatura_num(s: str) -> int:
    """Número de la signatura: "CV-VUT0052177-V" y "VT-52177-V" → 52177."""
    return int(re.sub(r"\D", "", s))


def _registro(fila: RtcvRow) -> dict:
    """Convierte una fila del CSV en las columnas de ``vivienda_turistica``."""
    direccion = parse_rtcv_address(fila.direccion)
    rc = fila.ref_catastral
    valida = rc is not None and is_valid_rc(rc)
    return {
        "signatura_num": signatura_num(fila.signatura),
        "ref_catastral": rc,
        "rc14": rc14(rc) if valida else None,
        "rc_valida": valida,
        "rc_origen": "gva" if valida else None,
        "direccion_raw": fila.direccion,
        "via_sigla": direccion.sigla,
        "via_nombre": direccion.via,
        "via_nombre_norm": direccion.via_norm,
        "numero": direccion.numero,
        "bloque": direccion.bloque,
        "escalera": direccion.escalera,
        "planta": direccion.planta,
        "puerta": direccion.puerta,
        "cp": fila.cp,
        "cod_provincia": fila.cod_provincia,
        "cod_municipio_ine": fila.cod_municipio,
        "municipio": fila.municipio,
        "nombre": fila.nombre,
        "web": fila.web,
        "plazas_totales": fila.plazas_totales,
        "dormitorios": fila.dormitorios,
        "superficie": fila.superficie,
        "rural": fila.rural,
        "estudio": fila.estudio,
        "fecha_alta": fila.fecha_alta,
    }


# Columnas que escribe la ingesta, en el mismo orden que ``_registro``.
CAMPOS = (
    "signatura_num", *CAMPOS_RC, "direccion_raw", "via_sigla", "via_nombre",
    "via_nombre_norm", "numero", "bloque", "escalera", "planta", "puerta", "cp",
    "cod_provincia", "cod_municipio_ine", "municipio", "nombre", "web",
    "plazas_totales", "dormitorios", "superficie", "rural", "estudio", "fecha_alta",
)


def _comparable(valor):
    # PostgreSQL devuelve NUMERIC como Decimal; el CSV nos da float.
    return float(valor) if isinstance(valor, Decimal) else valor


def _json(valor):
    return valor.isoformat() if isinstance(valor, date) else _comparable(valor)


def _ultima_correcta(conn: psycopg.Connection):
    return conn.execute(
        "SELECT filas_total, filas_valencia, hash FROM ingesta"
        " WHERE fuente = 'rtcv' AND resultado = 'ok' ORDER BY id DESC LIMIT 1"
    ).fetchone()


def _registrar_ingesta(conn, meta, file_hash, validacion, resultado: IngestResult) -> None:
    conn.execute(
        "INSERT INTO ingesta (fuente, resultado, filas_total, filas_valencia, altas, bajas,"
        " cambios, last_modified, hash, motivo)"
        " VALUES ('rtcv', %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            resultado.resultado,
            validacion.filas_total if validacion else None,
            validacion.filas_valencia if validacion else None,
            resultado.altas,
            resultado.bajas,
            resultado.cambios,
            meta.last_modified,
            file_hash,
            resultado.motivo,
        ),
    )


def ingest_rtcv(
    conn: psycopg.Connection,
    rows: list[RtcvRow],
    *,
    meta: ResourceMeta,
    file_hash: str,
    today: date,
    force: bool = False,
) -> IngestResult:
    """Aplica una descarga del RTCV a la base de datos."""
    anterior = _ultima_correcta(conn)

    # 1. Mismo fichero que la última vez: no hay nada que hacer.
    if anterior and anterior[2] == file_hash:
        resultado = IngestResult("sin_cambios")
        _registrar_ingesta(conn, meta, file_hash, None, resultado)
        return resultado

    # 2. Descarga sospechosa (truncada, vacía...): no se toca nada.
    validacion = validate(rows, anterior[0] if anterior else None, anterior[1] if anterior else None)
    if not validacion.ok and not force:
        resultado = IngestResult("abortada", motivo=validacion.motivo)
        _registrar_ingesta(conn, meta, file_hash, validacion, resultado)
        return resultado

    # 3. Todo lo demás va en una única transacción: o se aplica entero o nada.
    with conn.transaction():
        resultado = _aplicar(conn, rows, today)
        _registrar_ingesta(conn, meta, file_hash, validacion, resultado)
    return resultado


def _aplicar(conn: psycopg.Connection, rows: list[RtcvRow], today: date) -> IngestResult:
    columnas = ", ".join(CAMPOS)
    existentes = {
        fila[0]: (fila[1], dict(zip(CAMPOS, fila[2:])))
        for fila in conn.execute(f"SELECT signatura, estado, {columnas} FROM vivienda_turistica")
    }
    nuevas = {fila.signatura: _registro(fila) for fila in rows}

    altas, cambios, reactivaciones, eventos = [], [], [], []
    for signatura, registro in nuevas.items():
        if signatura not in existentes:
            altas.append({"signatura": signatura, **registro})
            eventos.append((signatura, today, "alta", None))
            continue

        estado, actual = existentes[signatura]
        if actual["rc_origen"] == "cruce_direccion" and not registro["rc_valida"]:
            registro.update({campo: actual[campo] for campo in CAMPOS_RC})
        if estado == "baja":
            reactivaciones.append(signatura)
            eventos.append((signatura, today, "reactivacion", None))
        diferencias = {
            campo: [_json(actual[campo]), _json(registro[campo])]
            for campo in CAMPOS
            if _comparable(actual[campo]) != _comparable(registro[campo])
        }
        if diferencias:
            cambios.append({"signatura": signatura, **registro})
            eventos.append((signatura, today, "cambio", Jsonb(diferencias)))

    bajas = [s for s, (estado, _) in existentes.items() if estado == "alta" and s not in nuevas]
    eventos.extend((signatura, today, "baja", None) for signatura in bajas)

    with conn.cursor() as cur:
        if altas:
            cur.executemany(
                f"INSERT INTO vivienda_turistica (signatura, {columnas}, estado, primera_vez_visto, ultima_vez_visto)"
                f" VALUES (%(signatura)s, {', '.join(f'%({c})s' for c in CAMPOS)}, 'alta', %(hoy)s, %(hoy)s)",
                [{**registro, "hoy": today} for registro in altas],
            )
        if cambios:
            cur.executemany(
                f"UPDATE vivienda_turistica SET {', '.join(f'{c} = %({c})s' for c in CAMPOS)}"
                " WHERE signatura = %(signatura)s",
                cambios,
            )
        if reactivaciones:
            cur.execute(
                "UPDATE vivienda_turistica SET estado = 'alta', fecha_baja = NULL, fecha_baja_precision = NULL"
                " WHERE signatura = ANY(%s)",
                (reactivaciones,),
            )
        if bajas:
            cur.execute(
                "UPDATE vivienda_turistica SET estado = 'baja', fecha_baja = %s,"
                " fecha_baja_precision = 'dia_detectado' WHERE signatura = ANY(%s)",
                (today, bajas),
            )
        cur.execute(
            "UPDATE vivienda_turistica SET ultima_vez_visto = %s WHERE signatura = ANY(%s)",
            (today, list(nuevas)),
        )
        if eventos:
            cur.executemany(
                "INSERT INTO vivienda_evento (signatura, fecha, tipo, cambios) VALUES (%s, %s, %s, %s)",
                eventos,
            )

    return IngestResult(
        "ok",
        altas=len(altas),
        bajas=len(bajas),
        reactivaciones=len(reactivaciones),
        cambios=len(cambios),
    )
