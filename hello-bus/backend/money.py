"""What each operator has earned and is still owed. The admin page and the operator panel both use this.

Sales count a confirmed booking in full. For a cancelled booking, the part not refunded to the
passenger (the cancellation fee) is also a sale, so the operator gets their share of it, and Hello
Bus takes commission on it, as on any fare. Due = sales - commission - payouts already made.
"""

BALANCES_SQL = """
  SELECT o.id, o.name_gu, o.name_en, o.commission_pct, o.active,
         coalesce(s.sales,0) AS sales,
         round(coalesce(s.sales,0) * o.commission_pct / 100)::int AS commission,
         coalesce(p.paid,0) AS paid,
         (coalesce(s.sales,0) - round(coalesce(s.sales,0) * o.commission_pct / 100)::int - coalesce(p.paid,0)) AS due
  FROM operators o
  LEFT JOIN (SELECT b.operator_id,
                    sum(CASE WHEN bk.status = 'confirmed' THEN bk.amount
                             WHEN bk.status = 'cancelled' THEN bk.amount - coalesce(bk.refund_amount, bk.amount)
                             ELSE 0 END)::int AS sales
             FROM bookings bk
             JOIN trips t ON t.id = bk.trip_id JOIN buses b ON b.id = t.bus_id
             WHERE bk.status IN ('confirmed','cancelled') GROUP BY b.operator_id) s ON s.operator_id = o.id
  LEFT JOIN (SELECT operator_id, sum(amount)::int AS paid FROM payouts GROUP BY operator_id) p ON p.operator_id = o.id
"""


def balances(conn, operator_id: int | None = None):
    if operator_id is None:
        return conn.execute(BALANCES_SQL + " ORDER BY o.id").fetchall()
    return conn.execute(BALANCES_SQL + " WHERE o.id = %s", (operator_id,)).fetchone()
