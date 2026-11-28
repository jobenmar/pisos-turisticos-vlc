"""Conexión a PostgreSQL y aplicación de migraciones SQL."""

import os
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def connect(dsn: str | None = None) -> psycopg.Connection:
    """Abre una conexión en modo autocommit.

    En autocommit cada sentencia se confirma sola; cuando necesitemos que
    varias sentencias vayan juntas (todo o nada) usamos
    ``with conn.transaction():``.
    """
    return psycopg.connect(dsn or os.environ["DATABASE_URL"], autocommit=True)


def apply_migrations(conn: psycopg.Connection, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Aplica en orden los ficheros ``*.sql`` pendientes y devuelve sus nombres."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            nombre      TEXT PRIMARY KEY,
            aplicada_en TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    ya_aplicadas = {fila[0] for fila in conn.execute("SELECT nombre FROM schema_migrations")}

    aplicadas = []
    for fichero in sorted(migrations_dir.glob("*.sql")):
        if fichero.name in ya_aplicadas:
            continue
        # La migración y su registro van en la misma transacción: si el SQL
        # falla a medias, no queda nada aplicado ni registrado.
        with conn.transaction():
            conn.execute(fichero.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (nombre) VALUES (%s)", (fichero.name,))
        aplicadas.append(fichero.name)
    return aplicadas
