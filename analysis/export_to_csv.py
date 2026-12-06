"""
export_to_csv.py
------------------
Dependency-free (stdlib only) export of the Mission Controller's SQLite
data to CSV, so researchers can open it in R, Excel, or anything else
without needing any Python packages installed. Also useful as a quick
sanity check that the database has real data in it.

Usage:
    python export_to_csv.py /path/to/mission_controller.db ./csv_exports/
"""

import csv
import sqlite3
import sys
from pathlib import Path


def export_table(conn: sqlite3.Connection, table_name: str, out_dir: Path) -> int:
    cursor = conn.execute(f"SELECT * FROM {table_name}")
    columns = [description[0] for description in cursor.description]
    rows = cursor.fetchall()

    out_path = out_dir / f"{table_name}.csv"
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)

    print(f"Exported {len(rows)} rows from '{table_name}' -> {out_path}")
    return len(rows)


def main():
    if len(sys.argv) != 3:
        print("Usage: python export_to_csv.py <path_to_db> <output_directory>")
        sys.exit(1)

    db_path = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    if not db_path.exists():
        print(f"Database not found: {db_path}")
        sys.exit(1)

    conn = sqlite3.connect(db_path)
    try:
        for table in ("detections", "missions", "telemetry"):
            export_table(conn, table, out_dir)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
