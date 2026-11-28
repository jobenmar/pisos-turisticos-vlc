import os

import pytest

from vutvlc.db import apply_migrations, connect

TEST_DSN = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://vut:vut@localhost:5433/vutvlc_test"
)

# Tablas que no se vacían entre tests: el registro de migraciones y la
# tabla de sistemas de referencia que crea PostGIS.
NO_TRUNCAR = {"schema_migrations", "spatial_ref_sys"}


@pytest.fixture(scope="session")
def _esquema_migrado():
    with connect(TEST_DSN) as conn:
        apply_migrations(conn)


@pytest.fixture
def db(_esquema_migrado):
    """Conexión a la BD de tests con el esquema al día; la vacía al terminar."""
    with connect(TEST_DSN) as conn:
        yield conn
        tablas = [
            fila[0]
            for fila in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
            if fila[0] not in NO_TRUNCAR
        ]
        if tablas:
            conn.execute(f"TRUNCATE {', '.join(tablas)} RESTART IDENTITY CASCADE")


@pytest.fixture
def db_vacia():
    """Conexión a una BD sin ninguna migración aplicada.

    Borra el esquema public entero. Al terminar vuelve a migrar para que
    el resto de tests encuentre el esquema completo.
    """
    with connect(TEST_DSN) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        yield conn
        apply_migrations(conn)
