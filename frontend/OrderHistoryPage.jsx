
import React, { useEffect, useState } from "react";
import { ArrowLeft, Ticket } from "lucide-react";
import "./OrderHistory.css";

export default function OrderHistoryPage({ auth, navigate }) {
  const { authFetch } = auth;

  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [busy, setBusy] = useState(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    setLoading(true);
    setError("");

    authFetch("/orders", { signal: controller.signal })
      .then((data) => {
        if (active) setOrders(data.orders || []);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [authFetch, retry]);

  async function viewOrder(orderId) {
    setBusy(orderId);
    setError("");
    setMessage("");

    try {
      const data = await authFetch(
        `/orders/${encodeURIComponent(orderId)}`
      );

      setSelectedOrder(data.order);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  }

  async function cancelOrder(orderId) {
    const confirmed = window.confirm(
      "Are you sure you want to cancel this order?"
    );

    if (!confirmed) return;

    setBusy(orderId);
    setError("");
    setMessage("");

    try {
      const data = await authFetch(
        `/orders/${encodeURIComponent(orderId)}/cancel`,
        { method: "POST" }
      );

      setOrders((previous) =>
        previous.map((order) =>
          order.order_id === orderId
            ? data.order
            : order
        )
      );

      setSelectedOrder((previous) =>
        previous?.order_id === orderId
          ? data.order
          : previous
      );

      setMessage("Order cancelled successfully.");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  }

  function formatDate(value) {
    if (!value) return "Unavailable";
    const date = new Date(value);

    return Number.isNaN(date.getTime())
      ? "Unavailable"
      : date.toLocaleString();
  }

  function formatPrice(value) {
    return `$${Number(value || 0).toFixed(2)}`;
  }

  return (
    <div className="order-history">
      <button
        className="secondary-btn"
        onClick={() => navigate("/")}
      >
        <ArrowLeft size={16} />
        Back to Movies
      </button>

      <h1>
        <Ticket size={28} /> Order History
      </h1>

      <p>View and manage your movie bookings.</p>

      {error && (
        <p className="order-error" role="alert">
          {error}
        </p>
      )}

      {message && (
        <p className="order-success" role="status">
          {message}
        </p>
      )}

      {loading && <p>Loading your orders...</p>}

      {!loading && error && orders.length === 0 && (
        <button
          className="secondary-btn"
          onClick={() => setRetry((n) => n + 1)}
        >
          Retry
        </button>
      )}

      {!loading && !error && orders.length === 0 && (
        <div className="order-empty">
          <Ticket size={38} />
          <h2>No orders yet</h2>
          <p>Your movie bookings will appear here.</p>

          <button
            className="primary-btn"
            onClick={() => navigate("/")}
          >
            Browse Movies
          </button>
        </div>
      )}

      <div className="order-list">
        {orders.map((order) => {
          const upcoming =
            order.status === "Confirmed" &&
            new Date(order.start_time).getTime() > Date.now();

          return (
            <article
              className="order-card"
              key={order.order_id}
            >
              {order.poster_url && (
                <img
                  className="order-poster"
                  src={order.poster_url}
                  alt={order.movie_title}
                />
              )}

              <div className="order-information">
                <h2>{order.movie_title}</h2>

                <span
                  className={`order-status ${
                    order.status === "Cancelled"
                      ? "cancelled"
                      : upcoming
                      ? "upcoming"
                      : "past"
                  }`}
                >
                  {upcoming ? "Upcoming" : order.status}
                </span>

                <p>
                  Booking #: {order.booking_number}
                </p>

                <p>
                  Showtime: {formatDate(order.start_time)}
                </p>

                <p>Showroom: {order.showroom_name}</p>

                <p>
                  Seats: {(order.seats || []).join(", ")}
                </p>

                <p>Total: {formatPrice(order.total)}</p>

                {order.refund && (
                  <p>
                    Refund: {formatPrice(order.refund.amount)}
                  </p>
                )}

                <div className="order-actions">
                  <button
                    className="secondary-btn"
                    disabled={busy !== null}
                    onClick={() => viewOrder(order.order_id)}
                  >
                    View Details
                  </button>

                  {upcoming && (
                    <button
                      className="order-cancel-btn"
                      disabled={
                        !order.can_cancel ||
                        busy !== null ||
                        new Date(order.start_time).getTime() -
                          Date.now() < 3600000
                      }
                      onClick={() => cancelOrder(order.order_id)}
                    >
                      Cancel Order
                    </button>
                  )}
                </div>

                {upcoming && !order.can_cancel && (
                  <small>
                    Cancellations close 60 minutes
                    before showtime.
                  </small>
                )}
              </div>
            </article>
          );
        })}
      </div>

      {selectedOrder && (
        <section className="order-details">
          <h2>Order Details</h2>

          <button
            className="secondary-btn"
            onClick={() => setSelectedOrder(null)}
          >
            Close Details
          </button>

          <h3>{selectedOrder.movie_title}</h3>

          <p>
            Booking #: {selectedOrder.booking_number}
          </p>

          <p>Status: {selectedOrder.status}</p>

          <p>
            Showtime: {formatDate(selectedOrder.start_time)}
          </p>

          <h3>Tickets</h3>

          {(selectedOrder.tickets || []).map((ticket) => (
            <div
              className="order-ticket"
              key={ticket.ticket_number}
            >
              <p>Ticket #: {ticket.ticket_number}</p>

              <p>
                Seat {ticket.seat_id} —
                {" "}{ticket.category}
              </p>

              <p>{formatPrice(ticket.price)}</p>
            </div>
          ))}

          <p>
            Subtotal: {formatPrice(selectedOrder.subtotal)}
          </p>

          <p>
            Booking Fee: {formatPrice(selectedOrder.booking_fee)}
          </p>

          <p>Tax: {formatPrice(selectedOrder.tax)}</p>

          <strong>
            Total: {formatPrice(selectedOrder.total)}
          </strong>

          {selectedOrder.refund && (
            <p>
              Refund: {formatPrice(selectedOrder.refund.amount)}
            </p>
          )}
        </section>
      )}
    </div>
  );
}
