from dataclasses import replace
from datetime import date

from vutvlc.ingest.rtcv_ingest import CAMPOS, _registro, ingest_rtcv, signatura_num
from vutvlc.sources.rtcv import ResourceMeta, RtcvRow

META = ResourceMeta("tur-gestur-vt", "https://x/lista.csv", "2026-11-25T15:27:11")
DIA1, DIA2, DIA3 = date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 27)
RC_VALIDA = "4818501YJ2741H0052FX"


def fila(n: int, **cambios) -> RtcvRow:
    base = RtcvRow(
        signatura=f"CV-VUT{n:07d}-V",
        ref_catastral=None,
        direccion=f"CL CUENCA, {n}, Pl:01 Pt:02",
        cp="46007",
        cod_provincia="46",
        cod_municipio="250",
        municipio="VALÈNCIA",
        nombre=f"Vivienda {n}",
        web=None,
        plazas_totales=4,
        dormitorios=2,
        superficie=80.0,
        rural=False,
        estudio=False,
        fecha_alta=date(2024, 1, 1),
    )
    return replace(base, **cambios)


def filas(*numeros: int) -> list[RtcvRow]:
    return [fila(n) for n in numeros]


def ingerir(db, rows, dia, file_hash=None, force=False):
    return ingest_rtcv(db, rows, meta=META, file_hash=file_hash or f"hash-{dia}", today=dia, force=force)


def vivienda(db, n):
    cur = db.execute(
        "SELECT estado, fecha_baja, fecha_baja_precision, primera_vez_visto, ultima_vez_visto,"
        " plazas_totales, ref_catastral, rc14, rc_valida, rc_origen, via_nombre, planta"
        " FROM vivienda_turistica WHERE signatura = %s",
        (f"CV-VUT{n:07d}-V",),
    )
    nombres = [c.name for c in cur.description]
    return dict(zip(nombres, cur.fetchone()))


def eventos(db, tipo=None):
    sql = "SELECT signatura, fecha, tipo, cambios FROM vivienda_evento"
    if tipo:
        return db.execute(sql + " WHERE tipo = %s ORDER BY id", (tipo,)).fetchall()
    return db.execute(sql + " ORDER BY id").fetchall()


def ultima_ingesta(db):
    return db.execute(
        "SELECT resultado, motivo, altas, bajas, cambios, filas_total, filas_valencia, hash"
        " FROM ingesta ORDER BY id DESC LIMIT 1"
    ).fetchone()


def test_campos_match_registro():
    assert tuple(_registro(fila(1))) == CAMPOS


def test_signatura_num():
    assert signatura_num("CV-VUT0052177-V") == 52177
    assert signatura_num("VT-52177-V") == 52177


def test_first_ingest_inserts(db):
    resultado = ingerir(db, filas(1, 2, 3), DIA1)

    assert (resultado.resultado, resultado.altas, resultado.bajas) == ("ok", 3, 0)
    v = vivienda(db, 1)
    assert v["estado"] == "alta"
    assert v["primera_vez_visto"] == v["ultima_vez_visto"] == DIA1
    assert (v["via_nombre"], v["planta"]) == ("CUENCA", "01")
    assert len(eventos(db, "alta")) == 3
    assert ultima_ingesta(db)[:2] == ("ok", None)


def test_missing_row_becomes_baja(db):
    ingerir(db, filas(*range(1, 21)), DIA1)

    resultado = ingerir(db, filas(*range(1, 20)), DIA2)  # falta la 20

    assert resultado.bajas == 1
    v = vivienda(db, 20)
    assert (v["estado"], v["fecha_baja"], v["fecha_baja_precision"]) == ("baja", DIA2, "dia_detectado")
    assert v["ultima_vez_visto"] == DIA1
    assert [(e[0], e[1]) for e in eventos(db, "baja")] == [("CV-VUT0000020-V", DIA2)]
    assert vivienda(db, 1)["ultima_vez_visto"] == DIA2


def test_reappearing_row_reactivates(db):
    ingerir(db, filas(*range(1, 21)), DIA1)
    ingerir(db, filas(*range(1, 20)), DIA2)

    resultado = ingerir(db, filas(*range(1, 21)), DIA3)

    assert resultado.reactivaciones == 1
    v = vivienda(db, 20)
    assert (v["estado"], v["fecha_baja"], v["fecha_baja_precision"]) == ("alta", None, None)
    assert [(e[0], e[1]) for e in eventos(db, "reactivacion")] == [("CV-VUT0000020-V", DIA3)]


def test_changed_field_records_cambio(db):
    ingerir(db, filas(1, 2), DIA1)

    resultado = ingerir(db, [fila(1, plazas_totales=6), fila(2)], DIA2)

    assert resultado.cambios == 1
    assert vivienda(db, 1)["plazas_totales"] == 6
    cambio = eventos(db, "cambio")
    assert len(cambio) == 1
    assert cambio[0][3] == {"plazas_totales": [4, 6]}


def test_unchanged_rows_record_no_events(db):
    ingerir(db, filas(1, 2), DIA1)

    resultado = ingerir(db, filas(1, 2), DIA2)

    assert (resultado.altas, resultado.bajas, resultado.cambios) == (0, 0, 0)
    assert len(eventos(db)) == 2  # solo las dos altas del día 1


def test_same_hash_is_sin_cambios(db):
    ingerir(db, filas(1, 2), DIA1, file_hash="abc")

    resultado = ingerir(db, filas(1), DIA1, file_hash="abc")

    assert resultado.resultado == "sin_cambios"
    assert vivienda(db, 2)["estado"] == "alta"
    assert len(eventos(db)) == 2
    assert ultima_ingesta(db)[0] == "sin_cambios"


def test_abort_does_not_touch_state(db):
    ingerir(db, filas(*range(1, 11)), DIA1)

    resultado = ingerir(db, filas(*range(1, 6)), DIA2)  # 50 % de las filas

    assert resultado.resultado == "abortada"
    assert "90%" in resultado.motivo
    assert all(vivienda(db, n)["estado"] == "alta" for n in range(1, 11))
    assert vivienda(db, 1)["ultima_vez_visto"] == DIA1
    resultado_bd, motivo, *_ = ultima_ingesta(db)
    assert resultado_bd == "abortada" and "90%" in motivo


def test_abort_does_not_block_next_ingest(db):
    ingerir(db, filas(*range(1, 11)), DIA1)
    ingerir(db, filas(*range(1, 6)), DIA2)

    resultado = ingerir(db, filas(*range(1, 11)), DIA3)

    # Se compara con la última ingesta correcta (día 1), no con la abortada.
    assert (resultado.resultado, resultado.bajas) == ("ok", 0)


def test_force_bypasses_validation(db):
    ingerir(db, filas(*range(1, 11)), DIA1)

    resultado = ingerir(db, filas(*range(1, 6)), DIA2, force=True)

    assert (resultado.resultado, resultado.bajas) == ("ok", 5)
    assert vivienda(db, 10)["estado"] == "baja"


def test_rc_fields(db):
    ingerir(db, [fila(1, ref_catastral=RC_VALIDA), fila(2, ref_catastral="4818501YJ2741H0052")], DIA1)

    valida = vivienda(db, 1)
    assert (valida["rc_valida"], valida["rc14"], valida["rc_origen"]) == (True, "4818501YJ2741H", "gva")
    invalida = vivienda(db, 2)
    assert (invalida["ref_catastral"], invalida["rc_valida"]) == ("4818501YJ2741H0052", False)
    assert (invalida["rc14"], invalida["rc_origen"]) == (None, None)


def test_rc_from_address_match_is_kept(db):
    # La Task 6 rellena la referencia de las viviendas que la GVA publica sin
    # ella. La ingesta del día siguiente no debe borrarla.
    ingerir(db, filas(1), DIA1)
    db.execute(
        "UPDATE vivienda_turistica SET ref_catastral = %s, rc14 = %s, rc_valida = TRUE,"
        " rc_origen = 'cruce_direccion' WHERE signatura = %s",
        (RC_VALIDA, RC_VALIDA[:14], "CV-VUT0000001-V"),
    )

    resultado = ingerir(db, filas(1), DIA2)

    assert resultado.cambios == 0
    v = vivienda(db, 1)
    assert (v["ref_catastral"], v["rc_origen"]) == (RC_VALIDA, "cruce_direccion")
