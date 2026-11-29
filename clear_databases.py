#!/usr/bin/env python3
"""Clear rows from SQLite databases in this project while keeping their schema.

Stop the Veritas services before running this script. By default it lists the
database files and row counts, then requires the word CLEAR. Pass --yes to skip
the prompt.
"""

import argparse
import os
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DATABASE_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".db3", ".s3db", ".sl3"}
SKIP_DIRECTORIES = {".git", ".venv", "node_modules", "__pycache__", "dist", "build"}


def quote_identifier(value):
    return '"' + value.replace('"', '""') + '"'


def discover_databases(root):
    for directory, child_directories, filenames in os.walk(root):
        child_directories[:] = [
            name for name in child_directories if name not in SKIP_DIRECTORIES
        ]
        for filename in filenames:
            path = Path(directory) / filename
            if path.suffix.lower() in DATABASE_SUFFIXES:
                yield path


def list_tables(connection):
    return [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]


def row_counts(path):
    with sqlite3.connect(path) as connection:
        tables = list_tables(connection)
        return {
            table: connection.execute(
                f"SELECT COUNT(*) FROM {quote_identifier(table)}"
            ).fetchone()[0]
            for table in tables
        }


def clear_database(path):
    connection = sqlite3.connect(path, timeout=15)
    try:
        # Clear all tables in one transaction. Disabling FK checks allows the
        # script to handle parent/child tables regardless of their names.
        connection.execute("PRAGMA foreign_keys = OFF")
        tables = list_tables(connection)
        connection.execute("BEGIN IMMEDIATE")
        for table in tables:
            connection.execute(f"DELETE FROM {quote_identifier(table)}")

        # Reset AUTOINCREMENT counters too, if this database uses them.
        has_sequence = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'"
        ).fetchone()
        if has_sequence:
            connection.execute("DELETE FROM sqlite_sequence")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    return row_counts(path)


def main():
    parser = argparse.ArgumentParser(
        description="Delete rows from project SQLite databases without dropping tables."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Directory tree to scan (default: this script's project directory).",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Clear the listed databases without asking for confirmation.",
    )
    args = parser.parse_args()
    root = args.root.resolve()
    candidates = list(discover_databases(root))

    databases = []
    for path in candidates:
        try:
            counts = row_counts(path)
        except sqlite3.DatabaseError as error:
            print(f"Skipping non-SQLite or unreadable file {path}: {error}")
            continue
        databases.append((path, counts))

    if not databases:
        print(f"No SQLite database files found under {root}")
        return

    for path, counts in databases:
        print(f"\n{path}")
        if counts:
            for table, count in counts.items():
                print(f"  {table}: {count} row(s)")
        else:
            print("  No application tables found.")

    if not args.yes:
        answer = input("\nDelete all listed rows and keep the schemas? Type CLEAR to continue: ")
        if answer.strip() != "CLEAR":
            print("Cancelled; no rows were deleted.")
            return

    for path, _ in databases:
        counts = clear_database(path)
        remaining = sum(counts.values())
        print(f"\nCleared {path} (remaining application rows: {remaining})")
        for table, count in counts.items():
            print(f"  {table}: {count} row(s)")


if __name__ == "__main__":
    main()
