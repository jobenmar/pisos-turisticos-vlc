import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from vutvlc.api.app import ATRIBUCION, app, get_conn
from vutvlc.normalize.refcat import rc_control
from vutvlc.search.index import rebuild_index

PARCELA = "4818501YJ2741H"


def rc(cargo: int) -> str:
    rc18 = f"{PARCELA}{cargo:04d}"
    return rc18 + rc_control(rc18)


def ingesta(db, fuente, dias):
    db.execute(
        "INSERT INTO ingesta (fuente, resultado, creada_en) VALUES (%s, 'ok', now() - make_interval(days => %s))",
        (fuente, dias),
    )


@pytest.fixture
def client(db):
    for cargo, (planta, puerta) in enumerate([("00", "01"), ("01", "01"), ("01", "02")], start=1):
        db.execute(
            "INSERT INTO catastro_inmueble (rc20, rc14, via_sigla, via_nombre, via_nombre_norm, numero,"
            " escalera, planta, puerta, uso, superficie, fecha_carga)"
            " VALUES (%s, %s, 'CL', 'CUENCA', 'CUENCA', '51', '1', %s, %s, 'V', 62, %s)",
            (rc(cargo), PARCELA, planta, puerta, date(2026, 8, 14)),
        )
    for n, cargo, estado in [(1, 2, "alta"), (2, 3, "baja")]:
        db.execute(
            "INSERT INTO vivienda_turistica (signatura, signatura_num, ref_catastral, rc14, rc_valida,"
            " rc_origen, direccion_raw, via_sigla, via_nombre, numero, planta, puerta, cod_provincia,"
            " cod_municipio_ine, estado, fecha_alta, fecha_baja, fecha_baja_precision)"
            " VALUES (%s, %s, %s, %s, TRUE, 'gva', 'CL CUENCA, 51', 'CL', 'CUENCA', '51', '01', %s,"
            " '46', '250', %s, '2020-01-01', %s, %s)",
            (f"CV-VUT{n:07d}-V", n, rc(cargo), PARCELA, f"0{cargo - 1}", estado,
             date(2025, 3, 1) if estado == "baja" else None, "intervalo" if estado == "baja" else None),
        )
    db.execute(
        "INSERT INTO vivienda_turistica (signatura, signatura_num, direccion_raw, via_sigla, via_nombre,"
        " numero, planta, puerta, cod_provincia, cod_municipio_ine, estado)"
        " VALUES ('CV-VUT0000003-V', 3, 'AV Reino de Valencia, 92 Pl:0 Pt:1', 'AV', 'Reino de Valencia',"
        " '92', '00', '01', '46', '250', 'alta')"
    )
    ingesta(db, "rtcv", 0)
    ingesta(db, "catastro_cat", 2)
    rebuild_index(db)

    app.dependency_overrides[get_conn] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_autocomplete_endpoint(client):
    respuesta = client.get("/api/autocompletar", params={"q": "cuenca 51"})

    assert respuesta.status_code == 200
    assert respuesta.json()[0]["rc14"] == PARCELA


def test_edificio_endpoint(client):
    datos = client.get(f"/api/edificio/{PARCELA}").json()

    assert (datos["n_registradas"], datos["n_bajas"]) == (1, 1)
    assert [u["estado"] for u in datos["unidades"]] == ["no_consta", "registrada", "baja"]


def test_edificio_no_existe(client):
    assert client.get("/api/edificio/9999999YJ9999A").status_code == 404


def test_api_does_not_expose_catastro_details(client):
    # Licencia del Catastro: solo datos para identificar el inmueble.
    texto = client.get(f"/api/edificio/{PARCELA}").text

    assert "superficie" not in texto and '"uso"' not in texto


def test_inmueble_dirty_input(client):
    sucia = f" {rc(2)[:7]} {rc(2)[7:14].lower()} {rc(2)[14:18]} {rc(2)[18:].lower()} "

    respuesta = client.get(f"/api/inmueble/{sucia}")

    assert respuesta.status_code == 200
    assert (respuesta.json()["rc20"], respuesta.json()["estado"]) == (rc(2), "registrada")


def test_inmueble_invalid(client):
    respuesta = client.get(f"/api/inmueble/{rc(2)[:18]}AA")

    assert respuesta.status_code == 422
    assert respuesta.json() == {"error": "referencia_no_valida"}
    assert "no_consta" not in respuesta.text


def test_inmueble_valid_but_unknown(client):
    assert client.get("/api/inmueble/9999999YJ9999A0001" + rc_control("9999999YJ9999A0001")).status_code == 404


def test_rc14_redirects(client):
    respuesta = client.get(f"/api/inmueble/{PARCELA}", follow_redirects=False)

    assert respuesta.status_code == 307
    assert respuesta.headers["location"] == f"/api/edificio/{PARCELA}"


def test_portal_endpoint(client):
    datos = client.get("/api/portal", params={"clave": "AV REINO VALENCIA 92"}).json()

    assert datos["rc14"] is None and datos["n_registradas"] == 1


def test_estado(client):
    datos = client.get("/api/estado").json()

    assert datos["desactualizado"] is False
    assert datos["totales"] == {"registradas": 2, "bajas": 1}
    assert datos["catastro_fecha_datos"] == "2026-08-14"


def test_estado_stale(client, db):
    db.execute("UPDATE ingesta SET creada_en = now() - interval '4 days' WHERE fuente = 'rtcv'")

    assert client.get("/api/estado").json()["desactualizado"] is True


def test_pages_have_attribution(client):
    for url in ["/", f"/edificio/{PARCELA}", "/portal?clave=AV%20REINO%20VALENCIA%2092"]:
        html = client.get(url).text
        assert ATRIBUCION in html
        assert "14/08/2026" in html  # fecha de los datos del Catastro (licencia)


def test_no_legal_words(client):
    html = client.get(f"/edificio/{PARCELA}").text.lower()

    assert "ilegal" not in html
    assert not re.search(r"\blegal\b", html)
    assert "información catastral" not in html  # licencia del Catastro


def test_status_texts(client):
    html = client.get(f"/edificio/{PARCELA}").text

    assert "Esta vivienda consta en el Registro de Turismo de la Comunitat Valenciana." in html
    assert "Esta vivienda estuvo registrada y fue dada de baja." in html
    assert "No consta como vivienda de uso turístico en el registro." in html
    assert "entre enero de 2025 y" in html  # baja con precisión "intervalo"


def test_status_text_shown_once(client, db):
    # Con varios pisos en el mismo estado, la explicación no se repite en cada uno.
    db.execute(
        "INSERT INTO vivienda_turistica (signatura, signatura_num, ref_catastral, rc14, rc_valida,"
        " rc_origen, direccion_raw, cod_provincia, cod_municipio_ine, estado)"
        " VALUES ('CV-VUT0000004-V', 4, %s, %s, TRUE, 'gva', 'CL CUENCA, 51', '46', '250', 'alta')",
        (rc(1), PARCELA),
    )

    html = client.get(f"/edificio/{PARCELA}").text

    assert html.count("Esta vivienda consta en el Registro de Turismo de la Comunitat Valenciana.") == 1


def test_highlighted_unit(client):
    html = client.get(f"/edificio/{PARCELA}", params={"rc20": rc(1)}).text

    etiqueta = re.search(rf'<[^>]*id="{rc(1)}"[^>]*>', html).group(0)  # da igual el orden de atributos
    assert "destacado" in etiqueta


def test_catastro_link(client):
    html = client.get(f"/edificio/{PARCELA}").text

    assert f"rc1={PARCELA[:7]}&amp;rc2={PARCELA[7:]}" in html


def test_portal_page_explains_missing_building(client):
    html = client.get("/portal", params={"clave": "AV REINO VALENCIA 92"}).text

    assert "No hemos podido identificar este edificio en el Catastro" in html


def test_page_not_found(client):
    assert client.get("/edificio/9999999YJ9999A").status_code == 404


def test_referencia_page_redirects(client):
    respuesta = client.get("/referencia", params={"rc": rc(2).lower()}, follow_redirects=False)

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == f"/edificio/{PARCELA}?rc20={rc(2)}"


def test_referencia_page_invalid(client):
    respuesta = client.get("/referencia", params={"rc": "12345"})

    assert respuesta.status_code == 422
    assert "Referencia catastral no válida" in respuesta.text


def test_stale_banner(client, db):
    db.execute("UPDATE ingesta SET creada_en = now() - interval '4 days' WHERE fuente = 'rtcv'")

    assert "Los datos pueden no estar actualizados" in client.get("/").text
