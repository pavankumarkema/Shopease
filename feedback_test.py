"""Test add_feedback() against orders in the configured ShopEase database.

Run:  python feedback_test.py
The test leaves one labeled feedback row in the database so it can be viewed in SQLite.
"""
import db
from db import init_db, query
import tools

STATUSES = ("processing", "shipped", "delivered", "cancelled", "returned")
BLOCKED = tuple(status for status in STATUSES if status != "delivered")
INVALID_IDS = ["ORD-00000", "ORD-99999", "not-an-order", ""]
TEST_COMMENT_PREFIX = "feedback_test:"


def check(label, actual, expected):
    assert actual == expected, f"{label}: expected {expected!r}, got {actual!r}"


def saved_rows(order_id=None):
    """Feedback rows created by this test."""
    sql, params = "SELECT * FROM feedback WHERE comment LIKE ?", [TEST_COMMENT_PREFIX + "%"]
    if order_id is not None:
        sql, params = sql + " AND order_id = ?", params + [order_id]
    return query(sql, params)


def email_for_order(order_id):
    rows = query(
        "SELECT c.email FROM orders o JOIN customers c ON c.customer_id = o.customer_id "
        "WHERE o.order_id = ?",
        (order_id,),
    )
    assert rows, f"Order {order_id} not found."
    return rows[0]["email"]


def pick_one_order_per_status():
    rows = query(
        "SELECT status, MIN(order_id) AS order_id FROM orders "
        "WHERE status != 'delivered' GROUP BY status ORDER BY status"
    )
    orders = {row["status"]: row["order_id"] for row in rows}

    existing_test_row = query(
        "SELECT f.order_id FROM feedback f JOIN orders o ON o.order_id = f.order_id "
        "WHERE o.status = 'delivered' AND f.comment LIKE ? ORDER BY f.feedback_id LIMIT 1",
        (TEST_COMMENT_PREFIX + "%",),
    )
    if existing_test_row:
        orders["delivered"] = existing_test_row[0]["order_id"]
    else:
        available_delivered_order = query(
            "SELECT o.order_id FROM orders o "
            "WHERE o.status = 'delivered' "
            "AND NOT EXISTS (SELECT 1 FROM feedback f WHERE f.order_id = o.order_id) "
            "ORDER BY o.order_id LIMIT 1"
        )
        assert available_delivered_order, "No delivered order without feedback is available for the test."
        orders["delivered"] = available_delivered_order[0]["order_id"]
    return orders


def test_each_status(orders):
    created_feedback = False
    for status, order_id in orders.items():
        text = f"{TEST_COMMENT_PREFIX} Feedback for a {status} order"
        email = email_for_order(order_id)
        rows = saved_rows(order_id)

        if status in BLOCKED:
            result = tools.add_feedback(order_id, email, 4, text)
            check(f"{status} error", result.get("error"),
                  "Feedback is only allowed for delivered orders.")
            check(f"{status} rows saved", len(rows), 0)
            print(f"{status:<10} order {order_id}: rejected, nothing saved")
        else:
            if not rows:
                result = tools.add_feedback(order_id, email, 4, text)
                check(f"{status} success", result.get("success"), True)
                rows = saved_rows(order_id)
                created_feedback = True
            check(f"{status} saved fields",
                  (rows[0]["order_id"], rows[0]["rating"], rows[0]["comment"]),
                  (order_id, 4, text))
            check(f"{status} rows saved", len(rows), 1)
            print(f"{status:<10} order {order_id}: accepted, row visible in feedback")
    return created_feedback


def test_invalid_orders(email):
    before = len(saved_rows())
    for bad_id in INVALID_IDS:
        result = tools.add_feedback(bad_id, email, 5, "This order does not exist")
        assert result.get("error") == f"Order {bad_id} not found.", f"{bad_id!r}: got {result}"
    check("rows saved for invalid ids", len(saved_rows()), before)
    print(f"invalid order IDs ({len(INVALID_IDS)} tried): all rejected, nothing saved")


def test_invalid_rating_and_duplicate_feedback(order_id, email):
    before = len(saved_rows(order_id))
    for rating in (0, 6, True, 4.5):
        result = tools.add_feedback(order_id, email, rating, "Invalid rating")
        assert result.get("error") == "Rating must be between 1 and 5.", f"{rating!r}: got {result}"
    check("rows saved for invalid ratings", len(saved_rows(order_id)), before)

    result = tools.add_feedback(order_id, email, 4, "Duplicate feedback")
    assert result.get("error") == "Feedback was already given for this order.", result
    check("rows saved after duplicate", len(saved_rows(order_id)), before)
    print("invalid ratings and duplicate feedback: rejected, no extra rows saved")


def main():
    init_db()
    orders = pick_one_order_per_status()
    check("statuses in database", set(orders), set(STATUSES))
    before = len(saved_rows())
    created_feedback = test_each_status(orders)
    email = email_for_order(orders["delivered"])
    test_invalid_orders(email)
    test_invalid_rating_and_duplicate_feedback(orders["delivered"], email)
    check("total test rows saved", len(saved_rows()), before + int(created_feedback))
    print(f"\nstatuses tested: {', '.join(orders)}")
    print(f"SQLite database: {db.DB_PATH}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
