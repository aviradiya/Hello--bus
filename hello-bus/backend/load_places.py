"""Load Gujarat talukas and villages from a CSV into the places tables.

    python load_places.py data/sample_places.csv            # load
    python load_places.py yourfile.csv --dry-run            # check only, change nothing

CSV columns (header row required, UTF-8):
    district_en, taluka_en, taluka_gu, name_en, name_gu, kind      (kind: city | town | village)

district_en must be one of the districts already in the database (Surat plus the 7 districts).
Get the real village list from the official Gujarat / census directory and arrange it into
these columns. data/sample_places.csv is only a SMALL SAMPLE of taluka headquarter towns:
check it against the official list before relying on it. Re-running is safe: rows that already
exist are skipped.
"""
import csv
import os
import sys

import psycopg
from psycopg.rows import dict_row

KINDS = {"city", "town", "village"}


def main(path, dry):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    need = {"district_en", "taluka_en", "taluka_gu", "name_en", "name_gu", "kind"}
    if not rows or not need <= set(rows[0]):
        sys.exit("CSV must have the columns: " + ", ".join(sorted(need)))
    class DryRun(Exception):
        pass

    added = skipped = 0
    try:
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            with conn.transaction():          # all or nothing; an error part-way leaves the database unchanged
                dist = {r["name_en"]: r["id"] for r in conn.execute("SELECT id, name_en FROM districts").fetchall()}
                for n, r in enumerate(rows, 2):
                    r = {k: (v or "").strip() for k, v in r.items()}
                    if r["district_en"] not in dist:
                        sys.exit(f"line {n}: unknown district {r['district_en']!r}. Known: {', '.join(sorted(dist))}")
                    if r["kind"] not in KINDS or not r["name_en"] or not r["name_gu"] or not r["taluka_en"] or not r["taluka_gu"]:
                        sys.exit(f"line {n}: missing name or bad kind (use city, town or village)")
                    conn.execute("INSERT INTO talukas (district_id, name_gu, name_en) VALUES (%s,%s,%s) "
                                 "ON CONFLICT (district_id, name_en) DO NOTHING", (dist[r["district_en"]], r["taluka_gu"], r["taluka_en"]))
                    tid = conn.execute("SELECT id FROM talukas WHERE district_id=%s AND name_en=%s",
                                       (dist[r["district_en"]], r["taluka_en"])).fetchone()["id"]
                    cur = conn.execute("INSERT INTO places (taluka_id, kind, name_gu, name_en) VALUES (%s,%s,%s,%s) "
                                       "ON CONFLICT (taluka_id, name_en) DO NOTHING RETURNING id", (tid, r["kind"], r["name_gu"], r["name_en"]))
                    if cur.fetchone():
                        added += 1
                    else:
                        skipped += 1
                if dry:
                    raise DryRun()
    except DryRun:
        pass
    print(f"{'DRY RUN: would add' if dry else 'Added'} {added} places, {skipped} already existed.")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    main(args[0], "--dry-run" in sys.argv)
