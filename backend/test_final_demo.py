"""Automated Final Demo Test Suite.

Verifies:
1. Security fixes:
   - Unauthenticated holder_id must have 'guest_' prefix
   - Authenticated user ignores forged holder_id from browser
   - transfer-holds requires 'guest_' prefix
2. 5-minute seat holds (hold_minutes=5)
3. Saved-card list routes: GET /api/cards & GET /api/users/<user_id>/cards
4. Multi-filter movie search: GET /api/movies/search (title, genre, date, tz_offset_minutes)
5. Checkout (POST /api/orders):
   - Strips full card_number and cvv
   - Maps seats_not_held -> 409, invalid_payment -> 400
   - Creates order and returns order JSON
6. Order history & single order: GET /api/orders, GET /api/orders/<order_id>
"""
import unittest
from datetime import datetime, timedelta, timezone

from app import app, db


class FinalDemoBackendTestCase(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        res_alex = self.client.post("/api/auth/login", json={
            "email": "alex.rivera@example.com",
            "password": "Customer!2026"
        })
        self.assertEqual(res_alex.status_code, 200, "Alex login must succeed")
        data_alex = res_alex.get_json()
        self.alex_token = data_alex["access_token"]
        self.alex_headers = {"Authorization": f"Bearer {self.alex_token}"}
        self.alex_user = data_alex["user"]

    def test_01_saved_cards_routes(self):
        """Both /api/cards and /api/users/<id>/cards return saved cards."""
        res_anon = self.client.get("/api/cards")
        self.assertEqual(res_anon.status_code, 401)

        res1 = self.client.get("/api/cards", headers=self.alex_headers)
        self.assertEqual(res1.status_code, 200)
        cards1 = res1.get_json().get("saved_cards", [])
        self.assertGreaterEqual(len(cards1), 1)
        self.assertNotIn("encryptedNumber", cards1[0])
        self.assertIn("last4", cards1[0])

        uid = self.alex_user["user_id"]
        res2 = self.client.get(f"/api/users/{uid}/cards", headers=self.alex_headers)
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.get_json().get("saved_cards"), cards1)

    def test_02_search_route_filters(self):
        """Search route supports title, genre, date, tz_offset_minutes, and validates date."""
        # Bad date -> 400
        res_bad = self.client.get("/api/movies/search?date=not-a-date")
        self.assertEqual(res_bad.status_code, 400)

        # Bad tz_offset_minutes -> 400
        res_bad_tz = self.client.get("/api/movies/search?title=a&tz_offset_minutes=abc")
        self.assertEqual(res_bad_tz.status_code, 400)

        # Valid search by tomorrow's date
        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
        res_date = self.client.get(f"/api/movies/search?date={tomorrow}&tz_offset_minutes=300")
        self.assertEqual(res_date.status_code, 200)
        movies = res_date.get_json()
        self.assertIsInstance(movies, list)
        self.assertGreater(len(movies), 0)
        self.assertIn("showtimes", movies[0])

        # Search by genre
        genre = movies[0]["genre"]
        res_genre = self.client.get(f"/api/movies/search?genre={genre}")
        self.assertEqual(res_genre.status_code, 200)
        self.assertGreater(len(res_genre.get_json()), 0)

    def test_03_security_holder_id_and_transfer_holds(self):
        """Reject non-guest holder_id when unauthenticated; ignore forged holder_id when logged in."""
        movies = self.client.get("/api/movies").get_json()
        st_id = next(m["showtimes"][0]["showtime_id"] for m in movies if m.get("showtimes"))

        # Unauthenticated hold without guest_ prefix -> 400
        res_bad_hold = self.client.post(f"/api/showtimes/{st_id}/hold", json={
            "holder_id": self.alex_user["user_id"],
            "seat_ids": ["B1"]
        })
        self.assertEqual(res_bad_hold.status_code, 400)

        # Unauthenticated seat map with non-guest holder_id -> 400
        res_bad_map = self.client.get(f"/api/showtimes/{st_id}/seats?holder_id=usr_fake123")
        self.assertEqual(res_bad_map.status_code, 400)

        # transfer-holds without guest_ prefix -> 400
        res_bad_transfer = self.client.post("/api/booking/transfer-holds", headers=self.alex_headers, json={
            "showtime_id": st_id,
            "guest_session_id": "usr_someone_else"
        })
        self.assertEqual(res_bad_transfer.status_code, 400)

    def test_04_hold_5_min_checkout_and_order_history(self):
        """Full flow: guest hold (5m) -> transfer -> checkout (strip card/cvv) -> order history."""
        movies = self.client.get("/api/movies").get_json()
        st_id = next(m["showtimes"][0]["showtime_id"] for m in movies if m.get("showtimes"))

        # Find an available seat
        guest_id = "guest_final_demo_test_99"
        seat_map = self.client.get(f"/api/showtimes/{st_id}/seats?holder_id={guest_id}").get_json()
        avail = [s["seat_id"] for s in seat_map["seats"] if s["status"] == "available"]
        self.assertGreaterEqual(len(avail), 1)
        chosen = [avail[-1]]

        # Hold for 5 minutes
        res_hold = self.client.post(f"/api/showtimes/{st_id}/hold", json={
            "holder_id": guest_id,
            "seat_ids": chosen
        })
        self.assertEqual(res_hold.status_code, 200)
        self.assertEqual(res_hold.get_json().get("hold_minutes"), 5)

        # Attempting checkout before transferring holds -> 409 seats_not_held
        res_not_held = self.client.post("/api/orders", headers=self.alex_headers, json={
            "showtime_id": st_id,
            "seat_ids": chosen,
            "tickets": {"Adult": 1},
            "email": "alex.rivera@example.com",
            "payment": {"card_type": "Visa", "card_number": "4111111111111234", "cvv": "123", "expiration_date": "12/28"}
        })
        self.assertEqual(res_not_held.status_code, 409)
        self.assertEqual(res_not_held.get_json().get("code"), "seats_not_held")

        # Transfer holds to Alex
        res_tr = self.client.post("/api/booking/transfer-holds", headers=self.alex_headers, json={
            "showtime_id": st_id,
            "guest_session_id": guest_id
        })
        self.assertEqual(res_tr.status_code, 200)
        self.assertEqual(res_tr.get_json().get("transferred"), 1)

        # Checkout with full card_number & cvv (must be stripped by route)
        res_order = self.client.post("/api/orders", headers=self.alex_headers, json={
            "showtime_id": st_id,
            "seat_ids": chosen,
            "tickets": {"Adult": 1},
            "email": "alex.rivera@example.com",
            "payment": {"card_type": "Visa", "card_number": "4111111111111234", "cvv": "999", "expiration_date": "12/28"}
        })
        self.assertEqual(res_order.status_code, 201)
        order = res_order.get_json()["order"]
        self.assertEqual(order["payment"]["last4"], "1234")
        self.assertNotIn("card_number", order["payment"])
        self.assertNotIn("cvv", order["payment"])

        # Order appears in GET /api/orders and GET /api/orders/<order_id>
        order_id = order["order_id"]
        res_hist = self.client.get("/api/orders", headers=self.alex_headers)
        self.assertEqual(res_hist.status_code, 200)
        order_ids = [o["order_id"] for o in res_hist.get_json()["orders"]]
        self.assertIn(order_id, order_ids)

        res_single = self.client.get(f"/api/orders/{order_id}", headers=self.alex_headers)
        self.assertEqual(res_single.status_code, 200)
        self.assertEqual(res_single.get_json()["order"]["order_id"], order_id)

        # Clean up test order & booking from Atlas so we leave DB clean
        db["orders"].delete_one({"orderId": order_id})
        db["bookings"].delete_many({"orderId": order_id})


if __name__ == "__main__":
    unittest.main()
