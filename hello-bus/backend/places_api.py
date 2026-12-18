"""Place suggestions and stop-to-stop search. Included from main.py:

    from places_api import router as places_router
    app.include_router(places_router)
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from main import audit, db, require_admin_key, require_operator_key

router = APIRouter()


@router.get("/places/suggest")
def suggest(q: str, limit: int = 8):
    """Type-ahead for the search box. Matches Gujarati or English names and aliases,
    tolerating small spelling differences (trigram similarity)."""
    q = q.strip()
    if len(q) < 2:
        return []
    sql = """
      SELECT p.id, p.kind, p.name_gu, p.name_en, t.name_gu AS taluka_gu, d.name_gu AS district_gu,
             greatest(similarity(p.name_gu, %(q)s), similarity(p.name_en, %(q)s),
                      coalesce((SELECT max(similarity(a, %(q)s)) FROM unnest(p.aliases) a), 0)) AS score
      FROM places p
      JOIN talukas t ON t.id = p.taluka_id
      JOIN districts d ON d.id = t.district_id
      WHERE p.status = 'approved'
        AND (p.name_gu ILIKE %(like)s OR p.name_en ILIKE %(like)s
             OR EXISTS (SELECT 1 FROM unnest(p.aliases) a WHERE a ILIKE %(like)s)
             OR p.name_gu %% %(q)s OR p.name_en %% %(q)s)
      ORDER BY (p.name_gu ILIKE %(prefix)s OR p.name_en ILIKE %(prefix)s) DESC, score DESC,
               CASE p.kind WHEN 'city' THEN 0 WHEN 'town' THEN 1 ELSE 2 END
      LIMIT %(limit)s
    """
    with db() as conn:
        return conn.execute(sql, {"q": q, "like": f"%{q}%", "prefix": f"{q}%", "limit": min(limit, 20)}).fetchall()


@router.get("/search/stops")
def search_stops(from_place: int, to_place: int, on: date):
    """Trips that stop at both places (from before to), with the stop-to-stop fare."""
    sql = """
      SELECT t.id AS trip_id, o.name_gu AS operator_gu, o.name_en AS operator_en, b.bus_type,
             t.departs_at + make_interval(mins => a.offset_min) AS boards_at,
             t.departs_at + make_interval(mins => z.offset_min) AS arrives_at,
             sf.fare,
             count(s.*) FILTER (WHERE s.status = 'available'
                                   OR (s.status = 'locked' AND s.locked_until < now())) AS seats_left
      FROM trips t
      JOIN trip_stops a ON a.trip_id = t.id AND a.place_id = %(f)s AND a.can_board
      JOIN trip_stops z ON z.trip_id = t.id AND z.place_id = %(t)s AND z.can_drop
                       AND z.stop_order > a.stop_order
      JOIN stop_fares sf ON sf.trip_id = t.id AND sf.from_place_id = a.place_id AND sf.to_place_id = z.place_id
      JOIN buses b ON b.id = t.bus_id
      JOIN operators o ON o.id = b.operator_id AND o.active
      JOIN trip_seats s ON s.trip_id = t.id
      WHERE t.status = 'scheduled'
        AND ((t.departs_at + make_interval(mins => a.offset_min)) AT TIME ZONE 'Asia/Kolkata')::date = %(d)s
        AND t.departs_at + make_interval(mins => a.offset_min) > now()
      GROUP BY t.id, o.id, b.id, a.offset_min, z.offset_min, sf.fare
      ORDER BY boards_at
    """
    with db() as conn:
        return conn.execute(sql, {"f": from_place, "t": to_place, "d": on}).fetchall()


class StopProposal(BaseModel):
    taluka_id: int
    name_gu: str = Field(min_length=2, max_length=80)
    name_en: str = Field(min_length=2, max_length=80)


@router.post("/operator/places")
def propose_place(p: StopProposal, operator_id: int = Depends(require_operator_key)):
    """An operator proposes a village or stop that is not listed. Admin approves it."""
    with db() as conn:
        if not conn.execute("SELECT 1 FROM talukas WHERE id = %s", (p.taluka_id,)).fetchone():
            raise HTTPException(422, "unknown taluka")
        row = conn.execute(
            """INSERT INTO places (taluka_id, kind, name_gu, name_en, status, added_by_operator)
               VALUES (%s,'village',%s,%s,'pending',%s)
               ON CONFLICT (taluka_id, name_en) DO NOTHING RETURNING id""",
            (p.taluka_id, p.name_gu.strip(), p.name_en.strip(), operator_id),
        ).fetchone()
        if row:
            audit(conn, {"type": "operator", "id": operator_id, "name": f"operator {operator_id}"},
                  "place.propose", row["id"], name=p.name_en)
    if not row:
        raise HTTPException(409, "this place already exists in that taluka")
    return {"place_id": row["id"], "status": "pending"}


@router.get("/admin/places/pending", dependencies=[Depends(require_admin_key)])
def pending_places():
    with db() as conn:
        return conn.execute("""SELECT p.id, p.name_gu, p.name_en, t.name_gu AS taluka_gu, d.name_gu AS district_gu,
                                      o.name_gu AS operator_gu
                               FROM places p JOIN talukas t ON t.id = p.taluka_id JOIN districts d ON d.id = t.district_id
                               LEFT JOIN operators o ON o.id = p.added_by_operator
                               WHERE p.status = 'pending' ORDER BY p.id""").fetchall()


@router.get("/talukas")
def talukas():
    """Every taluka with its district, for the operator's 'propose a new stop' form."""
    with db() as conn:
        return conn.execute("""SELECT t.id, t.name_gu, t.name_en, d.name_gu AS district_gu, d.name_en AS district_en
                               FROM talukas t JOIN districts d ON d.id = t.district_id
                               ORDER BY d.name_en, t.name_en""").fetchall()


@router.post("/admin/places/{place_id}/{decision}")
def decide_place(place_id: int, decision: str, actor: dict = Depends(require_admin_key)):
    if decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be approve or reject")
    status = "approved" if decision == "approve" else "rejected"
    with db() as conn:
        row = conn.execute("UPDATE places SET status = %s WHERE id = %s AND status = 'pending' RETURNING id, name_en",
                           (status, place_id)).fetchone()
        if row:
            audit(conn, actor, "place." + decision, place_id, name=row["name_en"])
    if not row:
        raise HTTPException(404, "no pending place with that id")
    return {"place_id": place_id, "status": status}
