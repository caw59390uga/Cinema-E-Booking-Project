"""Sprint 3 & Final Demo User, Booking, and Checkout APIs.

Implements showtime inspection, seat map retrieval, 5-minute seat holding,
pricing, hold transfer upon login, saved-card listing, checkout order creation
with confirmation email delivery, and order history/cancellation.
"""
import os
import re
import smtplib
import ssl
from email.message import EmailMessage

from flask import Blueprint, current_app, jsonify, request

from account_security import read_authenticated_user, smtp_ready
from models import (
    cancel_order, create_order, format_user, get_order, get_pricing,
    get_seat_map, get_showtime, hold_seats, list_orders_for_user, iso_utc,
    release_holds, transfer_holds,
)

HOLD_MINUTES = 5


def _holder_hold_expiry(db, showtime_id, holder_id):
    """Earliest server-side expiry among this visitor's held seats, or None."""
    if not holder_id:
        return None
    record = db["bookings"].find_one(
        {"showtimeId": showtime_id, "holderId": holder_id, "status": "held",
         "expiresAt": {"$exists": True}},
        {"expiresAt": 1, "_id": 0}, sort=[("expiresAt", 1)])
    return iso_utc(record.get("expiresAt")) if record else None


def _is_valid_guest_id(value):
    return isinstance(value, str) and value.startswith("guest_") and 6 < len(value) <= 120


def _resolve_holder(db, raw_holder_id=None, allow_none=False):
    """Resolve holder_id securely: authenticated userId first, or strict guest_ ID."""
    auth_user = read_authenticated_user(db["users"])
    if auth_user:
        return auth_user["userId"], None

    if raw_holder_id is None or raw_holder_id == "":
        if allow_none:
            return None, None
        return None, (jsonify({"error": "A guest session ID or active user session is required."}), 400)

    if not _is_valid_guest_id(raw_holder_id):
        return None, (jsonify({"error": "Invalid holder_id: unauthenticated sessions must use a 'guest_' prefix."}), 400)

    return raw_holder_id, None


def _strip_payment_secrets(payment):
    """Strip full card_number and cvv before passing payment details to create_order."""
    if not isinstance(payment, dict):
        return payment
    if payment.get("card_id"):
        return {"card_id": str(payment["card_id"]).strip()}

    raw_number = payment.get("card_number")
    if raw_number is not None:
        digits = re.sub(r"\D", "", str(raw_number))
        last4 = digits[-4:] if len(digits) >= 4 else ""
    else:
        last4 = str(payment.get("last4", "")).strip()

    cleaned = {
        "card_type": payment.get("card_type"),
        "last4": last4,
    }
    if payment.get("expiration_date") is not None:
        cleaned["expiration_date"] = payment.get("expiration_date")
    return cleaned


def _send_order_confirmation_email(order):
    """Send order confirmation email via SMTP, or log a demo notice if unconfigured."""
    to_email = order.get("email")
    if not to_email:
        return

    ticket_lines = "\n".join(
        f"  - Seat {t['seat_id']} ({t['category']}): ${t['price']:.2f} [Ticket #{t['ticket_number']}]"
        for t in order.get("tickets", [])
    )
    pay = order.get("payment") or {}
    body = (
        f"Thank you for your Cinema E-Booking order!\n\n"
        f"Booking Number: {order.get('booking_number')}\n"
        f"Order ID: {order.get('order_id')}\n"
        f"Movie: {order.get('movie_title')}\n"
        f"Showroom: {order.get('showroom_name')}\n"
        f"Showtime: {order.get('start_time')}\n\n"
        f"Tickets:\n{ticket_lines}\n\n"
        f"Subtotal: ${order.get('subtotal', 0):.2f}\n"
        f"Booking Fee: ${order.get('booking_fee', 0):.2f}\n"
        f"Tax: ${order.get('tax', 0):.2f}\n"
        f"Total Paid: ${order.get('total', 0):.2f} "
        f"({pay.get('card_type', 'Card')} ending in {pay.get('last4', '****')})\n"
    )

    if not smtp_ready():
        print(f"\n[DEMO ORDER CONFIRMATION EMAIL] To: {to_email}\n{body}")
        return

    mail = EmailMessage()
    mail["From"] = os.getenv("SMTP_USER")
    mail["To"] = to_email
    mail["Subject"] = f"Cinema E-Booking Confirmation: {order.get('booking_number')}"
    mail.set_content(body)

    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        if port == 465:
            with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, context=ssl.create_default_context(), timeout=12) as smtp:
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(mail)
        else:
            with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=12) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(mail)
    except Exception:
        current_app.logger.exception("Order %s created, but confirmation email delivery failed", order.get("order_id"))


def make_booking_blueprint(db):
    bp = Blueprint("booking_api", __name__, url_prefix="/api")

    @bp.get("/pricing")
    def pricing():
        """Retrieve ticket pricing by category, booking fee, and sales tax rate."""
        try:
            return jsonify(get_pricing(db)), 200
        except Exception:
            current_app.logger.exception("Unable to load pricing")
            return jsonify({"error": "Unable to load ticket pricing."}), 500

    @bp.get("/cards")
    def list_saved_cards():
        """Return the authenticated user's saved payment cards (type, last4, expiry)."""
        user = read_authenticated_user(db["users"])
        if user is None:
            return jsonify({"error": "Please sign in to view saved cards."}), 401
        return jsonify({"saved_cards": format_user(user).get("saved_cards", [])}), 200

    @bp.get("/showtimes/<showtime_id>")
    def showtime_details(showtime_id):
        """Retrieve details of a single showtime."""
        try:
            st = get_showtime(db, showtime_id)
            if not st:
                return jsonify({"error": "Showtime not found."}), 404
            return jsonify({"showtime": st}), 200
        except Exception:
            current_app.logger.exception("Unable to load showtime")
            return jsonify({"error": "Unable to load showtime details."}), 500

    @bp.get("/showtimes/<showtime_id>/seats")
    def seat_map(showtime_id):
        """Retrieve the seat layout and availability for a showtime."""
        try:
            holder_id, err = _resolve_holder(db, request.args.get("holder_id"), allow_none=True)
            if err:
                return err

            layout = get_seat_map(db, showtime_id, holder_id=holder_id)
            if layout is None:
                return jsonify({"error": "Showtime not found."}), 404
            layout["hold_expires_at"] = _holder_hold_expiry(db, showtime_id, holder_id)
            return jsonify(layout), 200
        except Exception:
            current_app.logger.exception("Unable to load seat map")
            return jsonify({"error": "Unable to load seat map."}), 500

    @bp.post("/showtimes/<showtime_id>/hold")
    def hold_seats_endpoint(showtime_id):
        """Reserve seats for 5 minutes for a guest or authenticated user session."""
        data = request.get_json(silent=True) or {}
        seat_ids = data.get("seat_ids")

        holder_id, err = _resolve_holder(db, data.get("holder_id"), allow_none=False)
        if err:
            return err

        if not isinstance(seat_ids, list) or not seat_ids:
            return jsonify({"error": "Please select at least one seat.", "reason": "no_seats"}), 400

        try:
            res = hold_seats(db, showtime_id, holder_id, seat_ids, hold_minutes=HOLD_MINUTES)
            if res.get("ok"):
                return jsonify({"ok": True, "seats": res.get("seats", []),
                                "hold_minutes": HOLD_MINUTES,
                                "expires_at": _holder_hold_expiry(db, showtime_id, holder_id)}), 200

            reason = res.get("reason")
            reason_map = {
                "seats_taken": ("One or more selected seats have already been taken.", 409),
                "too_many": ("You can select up to 8 seats per booking.", 422),
                "invalid_seat": ("One or more selected seats do not exist in this showroom.", 422),
                "showtime_started": ("This showtime has already started.", 422),
                "showtime_not_found": ("Showtime not found.", 404),
                "no_seats": ("Please select at least one seat.", 400),
            }
            msg, status_code = reason_map.get(reason, ("Unable to reserve seats.", 400))
            return jsonify({
                "error": msg,
                "reason": reason,
                "seats": res.get("seats", [])
            }), status_code
        except Exception:
            current_app.logger.exception("Unable to hold seats")
            return jsonify({"error": "Unable to reserve seats right now."}), 500

    @bp.post("/showtimes/<showtime_id>/release")
    def release_seats_endpoint(showtime_id):
        """Release held seats for this session/user."""
        data = request.get_json(silent=True) or {}
        seat_ids = data.get("seat_ids")

        holder_id, err = _resolve_holder(db, data.get("holder_id"), allow_none=False)
        if err:
            return err

        try:
            count = release_holds(db, showtime_id, holder_id, seat_ids)
            return jsonify({"ok": True, "released": count}), 200
        except Exception:
            current_app.logger.exception("Unable to release holds")
            return jsonify({"error": "Unable to release holds right now."}), 500

    @bp.post("/booking/transfer-holds")
    def transfer_holds_endpoint():
        """Transfer holds created by a guest_ session to the authenticated user."""
        user = read_authenticated_user(db["users"])
        if user is None:
            return jsonify({"error": "Please sign in to transfer held seats."}), 401

        data = request.get_json(silent=True) or {}
        showtime_id = data.get("showtime_id")
        guest_session_id = data.get("guest_session_id")

        if not showtime_id or not guest_session_id:
            return jsonify({"error": "showtime_id and guest_session_id are required."}), 400

        if not _is_valid_guest_id(guest_session_id):
            return jsonify({"error": "guest_session_id must start with 'guest_'."}), 400

        try:
            count = transfer_holds(db, showtime_id, guest_session_id, user["userId"])
            return jsonify({
                "ok": True,
                "message": f"Successfully transferred {count} seat(s) to your account.",
                "transferred": count
            }), 200
        except Exception:
            current_app.logger.exception("Unable to transfer holds")
            return jsonify({"error": "Unable to transfer seat holds."}), 500

    @bp.post("/booking/summary")
    def order_summary():
        """Calculate and return checkout order summary (login required)."""
        user = read_authenticated_user(db["users"])
        if user is None:
            return jsonify({"error": "Please log in to proceed to checkout."}), 401

        data = request.get_json(silent=True) or {}
        showtime_id = data.get("showtime_id")
        seat_ids = data.get("seat_ids") or []
        tickets = data.get("tickets") or {}

        if not showtime_id:
            return jsonify({"error": "showtime_id is required."}), 400

        if not isinstance(seat_ids, list) or not seat_ids:
            return jsonify({"error": "Please select at least one seat."}), 400

        if not isinstance(tickets, dict):
            return jsonify({"error": "Tickets breakdown must be provided."}), 400

        total_tickets = sum(int(v) for v in tickets.values() if isinstance(v, (int, float)) and v > 0)
        if total_tickets != len(seat_ids):
            return jsonify({
                "error": f"Selected seats ({len(seat_ids)}) must match the total number of tickets ({total_tickets})."
            }), 422

        try:
            st = get_showtime(db, showtime_id)
            if not st:
                return jsonify({"error": "Showtime not found."}), 404

            movie = db["movies"].find_one({"tmdb_id": st["tmdb_id"]}, {"_id": 0}) or {}
            pricing = get_pricing(db)
            prices = pricing.get("prices", {})

            breakdown = []
            subtotal = 0.0
            for category, count in tickets.items():
                count = int(count)
                if count <= 0:
                    continue
                price_per_ticket = float(prices.get(category, prices.get("Adult", 14.50)))
                cat_subtotal = round(count * price_per_ticket, 2)
                subtotal += cat_subtotal
                breakdown.append({
                    "type": category,
                    "count": count,
                    "price_per_ticket": price_per_ticket,
                    "subtotal": cat_subtotal
                })

            subtotal = round(subtotal, 2)
            booking_fee = round(float(pricing.get("booking_fee", 1.50)), 2)
            tax_rate = float(pricing.get("tax_rate", 0.07))
            sales_tax = round(subtotal * tax_rate, 2)
            grand_total = round(subtotal + booking_fee + sales_tax, 2)

            return jsonify({
                "movie": {
                    "tmdb_id": movie.get("tmdb_id"),
                    "title": movie.get("title", ""),
                    "poster_url": movie.get("poster_url", ""),
                    "rating": movie.get("rating", "NR"),
                    "runtime": movie.get("runtime", 120)
                },
                "showtime": {
                    "showtime_id": st.get("showtime_id"),
                    "showroom_id": st.get("showroom_id"),
                    "showroom_name": st.get("showroom_name", ""),
                    "start_time": st.get("start_time"),
                    "end_time": st.get("end_time")
                },
                "selected_seats": seat_ids,
                "tickets": tickets,
                "ticket_breakdown": breakdown,
                "total_before_tax": subtotal,
                "booking_fee": booking_fee,
                "sales_tax": sales_tax,
                "grand_total": grand_total,
                "user": {
                    "user_id": user.get("userId"),
                    "email": user.get("email"),
                    "first_name": user.get("firstName", ""),
                    "last_name": user.get("lastName", "")
                }
            }), 200
        except Exception:
            current_app.logger.exception("Unable to generate order summary")
            return jsonify({"error": "Unable to calculate order summary right now."}), 500

    @bp.post("/orders")
    def checkout_order():
        """Confirm checkout, create order from held seats, and send confirmation email."""
        user = read_authenticated_user(db["users"])
        if user is None:
            return jsonify({"error": "Please log in to complete checkout."}), 401

        data = request.get_json(silent=True) or {}
        showtime_id = data.get("showtime_id")
        seat_ids = data.get("seat_ids") or []
        tickets = data.get("tickets") or {}
        email = data.get("email") or user.get("email")
        clean_payment = _strip_payment_secrets(data.get("payment"))

        if not showtime_id:
            return jsonify({"error": "showtime_id is required.", "code": "showtime_not_found"}), 400

        try:
            order, err = create_order(
                db, user["userId"], showtime_id, seat_ids, tickets, email, clean_payment
            )
            if err:
                status_code = 409 if err.get("code") == "seats_not_held" else 400
                return jsonify({"error": err.get("message"), "code": err.get("code")}), status_code

            _send_order_confirmation_email(order)
            return jsonify({"message": "Order confirmed.", "order": order}), 201
        except Exception:
            current_app.logger.exception("Unable to complete checkout")
            return jsonify({"error": "Unable to complete your order right now."}), 500

    @bp.get("/orders")
    def list_orders():
        """Return the authenticated user's order history (newest first)."""
        user = read_authenticated_user(db["users"])
        if user is None:
            return jsonify({"error": "Please log in to view order history."}), 401
        try:
            orders = list_orders_for_user(db, user["userId"])
            return jsonify({"orders": orders}), 200
        except Exception:
            current_app.logger.exception("Unable to load order history")
            return jsonify({"error": "Unable to load order history."}), 500

    @bp.get("/orders/<order_id>")
    def get_single_order(order_id):
        """Return a single order belonging to the authenticated user."""
        user = read_authenticated_user(db["users"])
        if user is None:
            return jsonify({"error": "Please log in to view this order."}), 401
        try:
            order = get_order(db, order_id, user["userId"])
            if not order:
                return jsonify({"error": "Order not found."}), 404
            return jsonify({"order": order}), 200
        except Exception:
            current_app.logger.exception("Unable to load order %s", order_id)
            return jsonify({"error": "Unable to load order."}), 500

    @bp.post("/orders/<order_id>/cancel")
    def cancel_user_order(order_id):
        """Cancel an order up to 60 minutes before showtime."""
        user = read_authenticated_user(db["users"])
        if user is None:
            return jsonify({"error": "Please log in to cancel an order."}), 401
        try:
            order, err = cancel_order(db, order_id, user["userId"])
            if err:
                status_code = 404 if err.get("code") == "not_found" else 400
                return jsonify({"error": err.get("message"), "code": err.get("code")}), status_code
            return jsonify({"message": "Order cancelled.", "order": order}), 200
        except Exception:
            current_app.logger.exception("Unable to cancel order %s", order_id)
            return jsonify({"error": "Unable to cancel order right now."}), 500

    return bp
