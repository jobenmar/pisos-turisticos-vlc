"""Carga inicial: histórico de 2025 + primera descarga actual.

Orden:
1. Bajas del histórico, con su fecha exacta.
2. Primera ingesta del CSV actual. Si una baja del histórico vuelve a estar
   en alta, la ingesta la registra como reactivación.
3. Las viviendas en alta en enero de 2025 que hoy no aparecen se dieron de
   baja en algún momento entre esa fecha y hoy: precisión "intervalo".
"""

from dataclasses import dataclass
from datetime import date

import psycopg

from vutvlc.ingest.rtcv_ingest import IngestResult, ingest_rtcv
from vutvlc.normalize.address import (
    normalize_campo,
    normalize_planta,
    normalize_puerta,
    normalize_sigla,
    normalize_text,
)
from vutvlc.sources.rtcv import ResourceMeta, RtcvRow
from vutvlc.sources.rtcv_historico import HistRow


@dataclass(frozen=True)
class InitialLoadResult:
    bajas_historicas: int
    bajas_intervalo: int
    ingesta: IngestResult


def _existentes(conn: psycopg.Connection) -> set[str]:
    return {fila[0] for fila in conn.execute("SELECT signatura FROM vivienda_turistica")}


def _insertar_bajas(conn: psycopg.Connection, filas: list[HistRow], precision_de) -> int:
    """Inserta viviendas del histórico como bajas, con su evento de baja.

    ``precision_de(fila)`` devuelve (fecha_baja, precisión) para cada fila.
    """
    registros, eventos = [], []
    for fila in filas:
        fecha_baja, precision = precision_de(fila)
        registros.append(
            {
                "signatura": fila.signatura_nueva,
                "signatura_num": fila.signatura_num,
                "direccion_raw": fila.direccion,
                "via_sigla": normalize_sigla(fila.tipo_via) if fila.tipo_via else None,
                "via_nombre": fila.via,
                "via_nombre_norm": normalize_text(fila.via) if fila.via else None,
                "numero": normalize_campo(fila.numero),
                "bloque": normalize_campo(fila.bloque),
                "escalera": normalize_campo(fila.escalera),
                "planta": normalize_planta(fila.piso),
                "puerta": normalize_puerta(fila.puerta),
                "cp": fila.cp,
                "cod_provincia": fila.cod_provincia,
                "cod_municipio_ine": fila.cod_municipio,
                "municipio": fila.municipio,
                "nombre": fila.nombre,
                "plazas_totales": fila.plazas,
                "fecha_alta": fila.fecha_alta,
                "fecha_baja": fecha_baja,
                "fecha_baja_precision": precision,
            }
        )
        if fecha_baja:
            eventos.append((fila.signatura_nueva, fecha_baja, "baja"))

    if registros:
        columnas = list(registros[0])
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO vivienda_turistica ({', '.join(columnas)}, estado, rc_valida)"
                f" VALUES ({', '.join(f'%({c})s' for c in columnas)}, 'baja', FALSE)",
                registros,
            )
            cur.executemany(
                "INSERT INTO vivienda_evento (signatura, fecha, tipo) VALUES (%s, %s, %s)",
                eventos,
            )
    return len(registros)


def import_historico(conn: psycopg.Connection, rows: list[HistRow]) -> int:
    """Inserta las bajas del histórico que aún no tenemos, con su fecha exacta."""
    with conn.transaction():
        existentes = _existentes(conn)
        bajas = [
            fila for fila in rows
            if fila.estado == "BAJA" and fila.signatura_nueva and fila.signatura_nueva not in existentes
        ]
        insertadas = _insertar_bajas(
            conn, bajas, lambda f: (f.fecha_baja, "exacta_gva" if f.fecha_baja else None)
        )
        conn.execute(
            "INSERT INTO ingesta (fuente, resultado, filas_total, bajas) VALUES ('rtcv_historico', 'ok', %s, %s)",
            (len(rows), insertadas),
        )
    return insertadas


def mark_interval_bajas(conn: psycopg.Connection, hist_rows: list[HistRow], first_ingest_date: date) -> int:
    """Altas del histórico que no están en la primera ingesta actual → baja "intervalo"."""
    with conn.transaction():
        existentes = _existentes(conn)
        desaparecidas = [
            fila for fila in hist_rows
            if fila.estado == "ALTA" and fila.signatura_nueva and fila.signatura_nueva not in existentes
        ]
        return _insertar_bajas(conn, desaparecidas, lambda f: (first_ingest_date, "intervalo"))


def initial_load(
    conn: psycopg.Connection,
    hist_rows: list[HistRow],
    current_rows: list[RtcvRow],
    *,
    meta: ResourceMeta,
    file_hash: str,
    today: date,
) -> InitialLoadResult:
    bajas_historicas = import_historico(conn, hist_rows)
    ingesta = ingest_rtcv(conn, current_rows, meta=meta, file_hash=file_hash, today=today)
    # Si la primera ingesta no se aplicó, no sabemos qué viviendas siguen en
    # alta y no podemos deducir las bajas del intervalo.
    bajas_intervalo = mark_interval_bajas(conn, hist_rows, today) if ingesta.resultado == "ok" else 0
    return InitialLoadResult(bajas_historicas, bajas_intervalo, ingesta)
