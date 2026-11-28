from vutvlc.db import apply_migrations

TABLAS = {
    "vivienda_turistica",
    "vivienda_evento",
    "ingesta",
    "catastro_inmueble",
    "direccion_busqueda",
    "schema_migrations",
}
EXTENSIONES = {"postgis", "pg_trgm", "unaccent"}


def test_schema_tables_exist(db_vacia):
    aplicadas = apply_migrations(db_vacia)

    assert "001_schema.sql" in aplicadas
    tablas = {
        fila[0]
        for fila in db_vacia.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
    }
    assert TABLAS <= tablas
    extensiones = {fila[0] for fila in db_vacia.execute("SELECT extname FROM pg_extension")}
    assert EXTENSIONES <= extensiones


def test_migrations_idempotent(db_vacia):
    apply_migrations(db_vacia)

    assert apply_migrations(db_vacia) == []
