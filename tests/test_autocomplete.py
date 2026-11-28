from datetime import date

import pytest

from vutvlc.normalize.address import parse_rtcv_address
from vutvlc.search.index import autocomplete, rebuild_index, texto_busqueda

FECHA = date(2026, 8, 14)
CUENCA = "4818501YJ2741H"
REGNE = "7015918YJ2771E"
AJUNTAMENT = "5130618YJ2753A"
SUMSI = "6021702YJ2752B"
COLON_4, COLON_40 = "1111111YJ1111A", "2222222YJ2222B"


def vivienda(db, signatura, direccion, rc14=None, ref=None, provincia="46", municipio="250"):
    p = parse_rtcv_address(direccion)  # como hace la ingesta real
    db.execute(
        "INSERT INTO vivienda_turistica (signatura, signatura_num, ref_catastral, rc14, rc_valida,"
        " direccion_raw, via_sigla, via_nombre, numero, cod_provincia, cod_municipio_ine, estado)"
        " VALUES (%s, 1, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'alta')",
        (signatura, ref, rc14, ref is not None, direccion, p.sigla, p.via, p.numero, provincia, municipio),
    )


def inmueble(db, rc14, cargo, sigla, via, numero, escalera=None, planta=None, puerta=None):
    rc20 = f"{rc14}{cargo:04d}XX"
    db.execute(
        "INSERT INTO catastro_inmueble (rc20, rc14, via_sigla, via_nombre, via_nombre_norm, numero,"
        " escalera, planta, puerta, fecha_carga) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (rc20, rc14, sigla, via, via, numero, escalera, planta, puerta, FECHA),
    )


@pytest.fixture
def sembrado(db):
    # Viviendas del RTCV (dirección en crudo).
    vivienda(db, "CV-VUT0000001-V", "CL CUENCA, 51, Pl:00 Pt:01", CUENCA, CUENCA + "0001XX")
    vivienda(db, "CV-VUT0000002-V", "CL CUENCA, 51, Pl:00 Pt:02", CUENCA, CUENCA + "0002XX")
    vivienda(db, "CV-VUT0000003-V", "AV Reino de Valencia, 92 Pl:0 Pt:1", REGNE)
    vivienda(db, "CV-VUT0000004-V", "CL SIN CATASTRO, 7 Pl:1 Pt:1")  # sin edificio identificado
    vivienda(db, "CV-VUT0000005-A", "CL CUENCA, 51", provincia="03", municipio="014")  # Alicante
    # Inmuebles del Catastro: varios pisos por portal.
    for cargo, (planta, puerta) in enumerate([("00", "01"), ("00", "02"), ("01", "01")], start=1):
        inmueble(db, CUENCA, cargo, "CL", "CUENCA", "51", "1", planta, puerta)
    inmueble(db, REGNE, 1, "AV", "REGNE DE VALENCIA", "92", "1", "00", "21")
    inmueble(db, AJUNTAMENT, 1, "PZ", "AYUNTAMIENTO DEL", "1")
    inmueble(db, SUMSI, 1, "CL", "DR SUMSI", "40", "1", "01", "01")
    inmueble(db, COLON_40, 1, "CL", "COLON", "40")
    inmueble(db, COLON_4, 1, "CL", "COLON", "4")
    rebuild_index(db)
    return db


def test_texto_busqueda():
    assert texto_busqueda("C Lirio, 32 Bl:A") == "CL LIRIO 32 BL A"
    # Sin artículos ni partículas: el Catastro los pone al final ("AYUNTAMIENTO DEL").
    assert texto_busqueda("plaza del Ayuntamiento, 1") == "PZ AYUNTAMIENTO 1"
    assert texto_busqueda("PZ AYUNTAMIENTO DEL 1") == "PZ AYUNTAMIENTO 1"
    assert texto_busqueda("plaça de l'Ajuntament, 1") == "PZ AJUNTAMENT 1"
    # Abreviaturas del Catastro.
    assert texto_busqueda("CL DR SUMSI 40") == "CL DOCTOR SUMSI 40"


def test_rebuild_counts(sembrado):
    # 4 viviendas de València (la de Alicante no entra) + 6 portales del Catastro.
    origenes = dict(sembrado.execute("SELECT origen, count(*) FROM direccion_busqueda GROUP BY 1").fetchall())
    assert origenes == {"rtcv": 4, "catastro": 6}
    # Solo portales: ningún piso suelto del Catastro en el índice.
    assert sembrado.execute(
        "SELECT count(*) FROM direccion_busqueda WHERE origen = 'catastro' AND rc20 IS NOT NULL"
    ).fetchone()[0] == 0


def test_one_suggestion_per_building(sembrado):
    sugerencias = autocomplete(sembrado, "cuenca 51")

    cuenca = [s for s in sugerencias if s.rc14 == CUENCA]
    assert len(cuenca) == 1
    assert cuenca[0].texto == "CL CUENCA 51"  # el portal, no un piso concreto
    assert sugerencias[0].rc14 == CUENCA


def test_raw_text_match(sembrado):
    # El RTCV lo escribe en castellano y el Catastro en valenciano: se
    # encuentra por el texto en crudo del registro.
    sugerencias = autocomplete(sembrado, "reino de valencia 92")

    assert sugerencias[0].rc14 == REGNE
    assert sugerencias[0].texto == "AV REGNE DE VALENCIA 92"


def test_rtcv_without_building_is_suggested(sembrado):
    sugerencias = autocomplete(sembrado, "sin catastro 7")

    assert sugerencias[0].texto == "CL SIN CATASTRO, 7 Pl:1 Pt:1"
    assert (sugerencias[0].origen, sugerencias[0].rc14) == ("rtcv", None)
    assert sugerencias[0].clave_portal == "CL SIN CATASTRO 7"


def test_rtcv_without_building_grouped_by_portal(sembrado):
    vivienda(sembrado, "CV-VUT0000006-V", "CL SIN CATASTRO, 7 Pl:2 Pt:3")
    rebuild_index(sembrado)

    sugerencias = autocomplete(sembrado, "sin catastro 7")

    assert [s.clave_portal for s in sugerencias].count("CL SIN CATASTRO 7") == 1


def test_door_number_is_not_portal_number(sembrado):
    # "Pt:51" es la puerta 51 del número 59, no el número 51.
    vivienda(sembrado, "CV-VUT0000008-V", "CL CUENCA, 59 Pl:01 Pt:51", "4818508YJ2741H")
    rebuild_index(sembrado)

    sugerencias = autocomplete(sembrado, "cuenca 51")

    assert [s.rc14 for s in sugerencias].index(CUENCA) < [s.rc14 for s in sugerencias].index("4818508YJ2741H")


def test_nearby_building_shows_its_portal_not_a_flat(sembrado):
    # Al buscar "cuenca 51" puede salir el 59 como sugerencia cercana: debe
    # mostrarse como edificio ("CL CUENCA 59"), no con el texto de un piso.
    cuenca59 = "4818508YJ2741H"
    vivienda(sembrado, "CV-VUT0000009-V", "CL CUENCA, 59, Es:1 Pl:01 Pt:02", cuenca59)
    inmueble(sembrado, cuenca59, 1, "CL", "CUENCA", "59", "1", "01", "02")
    rebuild_index(sembrado)

    sugerencia = next(s for s in autocomplete(sembrado, "cuenca 51") if s.rc14 == cuenca59)

    assert sugerencia.texto == "CL CUENCA 59"


def test_first_number_is_the_portal(sembrado):
    assert autocomplete(sembrado, "cuenca 51 1 2")[0].rc14 == CUENCA


def test_corner_building_shows_registry_text(sembrado):
    # El registro dice "Blasco Ibáñez 100" y el Catastro registra ese edificio
    # por la otra calle de la esquina: se muestra el texto del registro.
    honduras = "8629702YJ2782H"
    vivienda(sembrado, "CV-VUT0000007-V", "AV BLASCO IBAÑEZ, 100 Pl:3 Pt:5", honduras)
    inmueble(sembrado, honduras, 1, "PZ", "HONDURAS", "35", "1", "03", "05")
    rebuild_index(sembrado)

    primera = autocomplete(sembrado, "blasco ibañez 100")[0]

    assert (primera.rc14, primera.texto) == (honduras, "AV BLASCO IBAÑEZ, 100 Pl:3 Pt:5")


@pytest.mark.parametrize("consulta", ["plaza del ayuntamiento 1", "PZ AYUNTAMIENTO DEL 1", "ayuntamiento 1"])
def test_articles_and_word_order(sembrado, consulta):
    sugerencias = autocomplete(sembrado, consulta)

    assert sugerencias and sugerencias[0].rc14 == AJUNTAMENT


def test_abbreviations(sembrado):
    assert autocomplete(sembrado, "doctor sumsi 40")[0].rc14 == SUMSI


def test_exact_number_first(sembrado):
    assert [s.rc14 for s in autocomplete(sembrado, "colon 4")][:2] == [COLON_4, COLON_40]
    assert autocomplete(sembrado, "colon 40")[0].rc14 == COLON_40


def test_accents(sembrado):
    assert autocomplete(sembrado, "cuénca 51") == autocomplete(sembrado, "cuenca 51")


def test_short_query(sembrado):
    assert autocomplete(sembrado, "cu") == []
    assert autocomplete(sembrado, " ,  ") == []


def test_unrelated_query_returns_nothing(sembrado):
    assert autocomplete(sembrado, "xyzzy 999") == []


def test_limit(sembrado):
    assert len(autocomplete(sembrado, "colon", limit=1)) == 1


def test_rebuild_idempotent(sembrado):
    antes = sembrado.execute("SELECT count(*) FROM direccion_busqueda").fetchone()[0]

    rebuild_index(sembrado)

    assert sembrado.execute("SELECT count(*) FROM direccion_busqueda").fetchone()[0] == antes
