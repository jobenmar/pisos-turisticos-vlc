from datetime import date

import pytest

from vutvlc.normalize.refcat import rc_control
from vutvlc.search.index import rebuild_index
from vutvlc.search.lookup import building, portal, unit

PARCELA = "4818501YJ2741H"
FECHA = date(2026, 8, 14)


def rc(cargo: int, parcela: str = PARCELA) -> str:
    rc18 = f"{parcela}{cargo:04d}"
    return rc18 + rc_control(rc18)


def inmueble(db, cargo, escalera, planta, puerta, parcela=PARCELA):
    db.execute(
        "INSERT INTO catastro_inmueble (rc20, rc14, via_sigla, via_nombre, via_nombre_norm, numero,"
        " escalera, planta, puerta, fecha_carga)"
        " VALUES (%s, %s, 'CL', 'CUENCA', 'CUENCA', '51', %s, %s, %s, %s)",
        (rc(cargo, parcela), parcela, escalera, planta, puerta, FECHA),
    )


def vivienda(db, n, *, ref=None, origen=None, rc14=None, estado="alta", planta=None, puerta=None,
             escalera=None, direccion="CL CUENCA, 51", via="CUENCA", numero="51"):
    db.execute(
        "INSERT INTO vivienda_turistica (signatura, signatura_num, ref_catastral, rc14, rc_valida,"
        " rc_origen, direccion_raw, via_sigla, via_nombre, numero, escalera, planta, puerta,"
        " cod_provincia, cod_municipio_ine, estado, fecha_alta, fecha_baja, fecha_baja_precision,"
        " plazas_totales)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, 'CL', %s, %s, %s, %s, %s, '46', '250', %s, %s, %s, %s, 4)",
        (
            f"CV-VUT{n:07d}-V", n, ref, rc14 or (ref[:14] if ref else None), ref is not None, origen,
            direccion, via, numero, escalera, planta, puerta, estado, date(2020, 1, 1),
            date(2025, 3, 1) if estado == "baja" else None,
            "dia_detectado" if estado == "baja" else None,
        ),
    )


@pytest.fixture
def edificio(db):
    # CL CUENCA 51: bajo + 3 pisos.
    inmueble(db, 1, "1", "00", "01")
    inmueble(db, 2, "1", "01", "01")
    inmueble(db, 3, "1", "01", "02")
    inmueble(db, 4, "1", "02", "01")
    vivienda(db, 1, ref=rc(2), origen="gva")                      # 1º 1ª registrada (referencia GVA)
    vivienda(db, 2, ref=rc(3), origen="gva", estado="baja")       # 1º 2ª dada de baja
    vivienda(db, 3, rc14=PARCELA, planta="02", puerta="01")       # 2º 1ª: solo dirección
    return db


def por_planta(resultado):
    return {(u.planta, u.puerta): u for u in resultado.unidades}


def test_building_statuses(edificio):
    resultado = building(edificio, PARCELA)

    unidades = por_planta(resultado)
    assert (unidades[("01", "01")].estado, unidades[("01", "01")].coincidencia) == ("registrada", "exacta_rc")
    assert (unidades[("01", "02")].estado, unidades[("01", "02")].coincidencia) == ("baja", "exacta_rc")
    assert (unidades[("02", "01")].estado, unidades[("02", "01")].coincidencia) == ("registrada", "por_direccion")
    assert (unidades[("00", "01")].estado, unidades[("00", "01")].coincidencia) == ("no_consta", None)
    assert (resultado.n_registradas, resultado.n_bajas) == (2, 1)
    assert resultado.direccion == "CL CUENCA 51"
    assert resultado.rc14 == PARCELA


def test_units_ordered_by_floor(edificio):
    plantas = [(u.planta, u.puerta) for u in building(edificio, PARCELA).unidades]

    assert plantas == [("00", "01"), ("01", "01"), ("01", "02"), ("02", "01")]


def test_registro_details(edificio):
    registro = por_planta(building(edificio, PARCELA))[("01", "02")].registros[0]

    assert (registro.signatura, registro.estado) == ("CV-VUT0000002-V", "baja")
    assert (registro.fecha_baja, registro.fecha_baja_precision) == (date(2025, 3, 1), "dia_detectado")
    assert (registro.fecha_alta, registro.plazas_totales) == (date(2020, 1, 1), 4)


def test_rc_from_address_cross_is_por_direccion(edificio):
    vivienda(edificio, 4, ref=rc(1), origen="cruce_direccion")

    bajo = por_planta(building(edificio, PARCELA))[("00", "01")]

    assert (bajo.estado, bajo.coincidencia) == ("registrada", "por_direccion")


def test_alta_wins_over_old_baja(edificio):
    vivienda(edificio, 5, ref=rc(3), origen="gva")  # 1º 2ª: baja antigua y alta nueva

    piso = por_planta(building(edificio, PARCELA))[("01", "02")]

    assert piso.estado == "registrada"
    assert {r.estado for r in piso.registros} == {"alta", "baja"}


def test_duplicate_rc_lists_all(edificio):
    vivienda(edificio, 6, ref=rc(2), origen="gva")

    piso = por_planta(building(edificio, PARCELA))[("01", "01")]

    assert len(piso.registros) == 2
    assert building(edificio, PARCELA).n_registradas == 3


def test_parcial(edificio):
    vivienda(edificio, 7, rc14=PARCELA)  # sin planta ni puerta

    resultado = building(edificio, PARCELA)

    assert [r.signatura for r in resultado.sin_piso] == ["CV-VUT0000007-V"]
    assert resultado.n_registradas == 3


def test_ambiguous_floor_goes_to_sin_piso(edificio):
    inmueble(edificio, 5, "2", "02", "01")  # otra 2º 1ª en la escalera 2
    vivienda(edificio, 8, rc14=PARCELA, planta="02", puerta="01")  # sin escalera: ¿cuál?

    resultado = building(edificio, PARCELA)

    assert "CV-VUT0000008-V" in [r.signatura for r in resultado.sin_piso]


def test_registered_rc_missing_in_catastro_is_listed(edificio):
    # La GVA publica una referencia que el Catastro no trae (36 casos reales).
    vivienda(edificio, 9, ref=rc(9), origen="gva", planta="03", puerta="01")

    resultado = building(edificio, PARCELA)

    extra = [u for u in resultado.unidades if u.rc20 == rc(9)]
    assert extra and (extra[0].planta, extra[0].puerta, extra[0].estado) == ("03", "01", "registrada")


def test_unknown_rc14_none(edificio):
    assert building(edificio, "9999999YJ9999A") is None


def test_building_only_in_rtcv(db):
    vivienda(db, 10, rc14="5555555YJ5555A")

    resultado = building(db, "5555555YJ5555A")

    assert resultado is not None and resultado.unidades == [] and len(resultado.sin_piso) == 1


def test_unit(edificio):
    resultado = unit(edificio, rc(2))

    assert (resultado.rc20, resultado.estado, resultado.coincidencia) == (rc(2), "registrada", "exacta_rc")
    assert unit(edificio, rc(1)).estado == "no_consta"
    assert unit(edificio, rc(7, "9999999YJ9999A")) is None


def test_portal_without_building(db):
    # Viviendas cuyo edificio no aparece en el Catastro: se agrupan por portal.
    for n, puerta in [(11, "01"), (12, "02")]:
        vivienda(db, n, planta="00", puerta=puerta, direccion=f"AV Reino de Valencia, 92 Pl:0 Pt:{puerta}",
                 via="Reino de Valencia", numero="92")
    db.execute("UPDATE vivienda_turistica SET via_sigla = 'AV'")
    rebuild_index(db)

    resultado = portal(db, "AV REINO VALENCIA 92")

    assert resultado.rc14 is None and resultado.clave_portal == "AV REINO VALENCIA 92"
    assert [(u.planta, u.puerta, u.estado) for u in resultado.unidades] == [("00", "01", "registrada"), ("00", "02", "registrada")]
    assert resultado.n_registradas == 2
    assert portal(db, "CL NO EXISTE 1") is None
