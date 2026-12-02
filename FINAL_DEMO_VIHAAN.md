# Final Demo — Vihaan: Search, Checkout, Countdown & Confirmation

Base: `main` commit `2aecde30e65138ee97170d2e2ff0d04da248494b` (Dec 1, 2026).

## Implemented
- Combined movie search: GET `/api/movies/search?title=...&genre=...&date=YYYY-MM-DD&tz_offset_minutes=...&status=...`.
- Checkout: GET `/api/cards` (authenticated) returns only masked card metadata; POST `/api/orders` saves demo order, no real financial charge. Both existing saved-card IDs and sanitized new-card metadata are supported.
- Hold clock: an absolute UTC expiration from the server (`expires_at` on hold response, `hold_expires_at` on seat map), not a 5-minute client-only guess. Existing held seats survive page reload and login transfer with the original expiration.
- Confirmation: uses the exact persisted order returned by POST `/api/orders`, including booking number, individual tickets, fees and totals. Only shown on successful response.

## Exact APIs
- POST `/api/showtimes/<showtime_id>/hold`: existing `{seat_ids:[...], holder_id:"guest_..."}` for guests, or no holder ID for authenticated users; response adds `expires_at` as UTC ISO timestamp.
- GET `/api/showtimes/<showtime_id>/seats`: response adds `hold_expires_at` (nullable) for requesting user/guest.
- GET `/api/cards`: bearer token required; `{saved_cards:[{card_id,card_type,last4,expiration_date}]}`.
- POST `/api/orders`: bearer token required, body `{showtime_id, seat_ids, tickets, email, payment:{card_id}}` OR `payment:{card_type,last4,expiration_date}`. On 201 returns `{message,order}`. On conflict returns `409` / `code=seats_not_held`. Do NOT send actual card number or CVV to backend for demo payment.
- Confirmation order fields: `booking_number`, `movie_title`, `showroom_name`, `start_time`, `tickets:[{ticket_number,seat_id,category,price}]`, `subtotal`, `booking_fee`, `tax`, `total`, `payment:{card_type,last4}`, `email`.

## Verification checklist (non-destructive first)
1. `python3 -m py_compile backend/*.py`; `cd frontend && npm ci && npm run build`.
2. Run backend (5000) and frontend (5173); recommendation service (5001) only needed for recommendations feature.
3. Check combined title / genre / date; check reset filters and empty states.
4. Sign in using a *test* user with saved card, and a test user without card. Verify proper display.
5. With a team-approved test showtime select seats: check 5:00 countdown and refresh not extending the hold. Confirm server rejects expired holds.
6. Submit a fictional demo card checkout; verify exactly one order was created and confirmation equals GET `/api/orders/<id>`.
7. Check error/invalid card path, 401 auth, 409 expired hold, duplicate submissions, concurrent users.
8. Keep secret `.env` files out of Git. Do not run `seed.py` on shared DB without permission.

## Scope / team coordination
- Jesse: final order API, card API, search and holder auth (already merged in `main`). One additive response change adds absolute expiry timestamps to those APIs for UI correctness.
- Kingsly: order history and recommendations (do not modify in this branch).
- This is a simulated payment demonstration, **not** a PCI-certified payment processor integration.
- If the backend returns an HTTP 500 or cannot connect to MongoDB, investigate backend logs; do not display fake confirmations.
