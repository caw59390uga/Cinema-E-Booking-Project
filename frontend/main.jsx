import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Search, Play, X, Clock3, Film, ChevronRight, Heart, LogOut,
  Clapperboard, CalendarDays, SlidersHorizontal,
  ArrowLeft, Check, User, Mail, Armchair
} from "lucide-react";
import "./styles.css";
import "./integration.css";
import "./FinalDemo.css";
import AccountPages from "./AccountPages.jsx";
import LoginPage from "./Loginpage.jsx";
import AdminHome from "./AdminHome.jsx";
import FavoritesPage from "./FavoritesPage.jsx";
import HeartButton from "./HeartButton.jsx";
import useAuth from "./hooks/useAuth.js";
import BookingPage from "./BookingPage.jsx";
import OrderHistoryPage from "./OrderHistoryPage.jsx";
import Recommendations from "./Recommendations.jsx";
const API_BASE =
  import.meta.env.VITE_API_URL || "http://127.0.0.1:5000/api";

const GENRES = [
  "All",
  "Action",
  "Comedy",
  "Drama",
  "Sci-Fi",
  "Horror",
  "Romance"
];

// Shown briefly while a saved login is being re-checked after a refresh.
function PageMessage({ text }) {
  return (
    <div className="account-screen">
      <p className="page-loading">{text}</p>
    </div>
  );
}

// Shows a showtime (an ISO time ending in Z) in the visitor's own time zone.
function formatShowtime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

// Sends the user to another page (used by the route guards).
function Redirect({ to, navigate, notice, notify }) {
  useEffect(() => {
    if (notice) notify(notice, "error");
    navigate(to, true);
  }, [to]);
  return null;
}

function App() {
  // ---- Login state (one copy for the whole app) ----
  const auth = useAuth();
  const isAdmin = auth.user?.user_type === "Admin";

  // ---- Simple page routing (works with the /account/* email links) ----
  const [path, setPath] = useState(() => window.location.pathname);
  useEffect(() => {
    const sync = () => setPath(window.location.pathname);
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  function navigate(to, replace = false) {
    const [pathname] = to.split("?");
    if (replace) window.history.replaceState({}, "", to);
    else window.history.pushState({}, "", to);
    setPath(pathname);
    window.scrollTo(0, 0);
  }

  // ---- Toast messages ----
  const [toast, setToast] = useState(null);
  const toastTimer = useRef(null);
  function showToast(message, kind = "info") {
    setToast({ message, kind });
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 3500);
  }

  // ---- Favorites ----
  const favoriteIds = useMemo(
    () => new Set(auth.user?.favorites || []),
    [auth.user]
  );
  const favoriteBusy = useRef(false);

  const [movies, setMovies] = useState([]);
  const [status, setStatus] = useState("Currently Running");
  const [genre, setGenre] = useState("All");
  const [search, setSearch] = useState("");
  const [showDate, setShowDate] = useState("");
  const searchSequence = useRef(0);
  const [selected, setSelected] = useState(null);
  const [bookingMovie, setBookingMovie] = useState(null);
  const [bookingShowtimeId, setBookingShowtimeId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function fetchMovies(url) {
    const sequence = ++searchSequence.current;
    setLoading(true);
    setError("");
    try {
      const res = await fetch(url);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Request failed (${res.status}).`);
      if (sequence === searchSequence.current) setMovies(data);
    } catch (err) {
      if (sequence !== searchSequence.current) return;
      setError(err.message || "Could not connect to the Flask API.");
      setMovies([]);
    } finally {
      if (sequence === searchSequence.current) setLoading(false);
    }
  }

  // Combined title + genre + local show date. Ignore stale API responses.
  useEffect(() => {
    const timer = setTimeout(() => {
      const params = new URLSearchParams();
      if (search.trim()) params.set("title", search.trim());
      if (genre !== "All") params.set("genre", genre);
      if (showDate) {
        params.set("date", showDate);
        const [year, month, day] = showDate.split("-").map(Number);
        const localDate = new Date(year, month - 1, day, 12, 0, 0);
        params.set("tz_offset_minutes", String(localDate.getTimezoneOffset()));
      }
      if (!search.trim()) params.set("status", status);
      const path = (search.trim() || genre !== "All" || showDate)
        ? `/movies/search?${params.toString()}`
        : `/movies?status=${encodeURIComponent(status)}`;
      fetchMovies(`${API_BASE}${path}`);
    }, search.trim() ? 250 : 0);
    return () => {
      clearTimeout(timer);
      ++searchSequence.current;
    };
  }, [status, genre, search, showDate]);

  const featured = useMemo(() => movies[0], [movies]);

  function changeStatus(next) {
    setSearch("");
    setGenre("All");
    setShowDate("");
    setStatus(next);
  }

  async function handleLogin(email, password) {
    const loggedIn = await auth.login(email, password);
    showToast(`Welcome back, ${loggedIn.first_name}!`, "success");
    navigate(loggedIn.user_type === "Admin" ? "/admin" : "/");
  }

  function handleLogout() {
    auth.logout();
    navigate("/");
    showToast("You have been signed out.", "success");
  }

  function handlePasswordChanged() {
    auth.logout();
    showToast("Password changed. Please sign in again.", "success");
    navigate("/login");
  }

  async function toggleFavorite(movie) {
    if (!auth.isAuthenticated) {
      showToast("Sign in to save favorites.", "error");
      navigate("/login");
      return;
    }
    if (favoriteBusy.current) return;
    favoriteBusy.current = true;

    const id = movie.tmdb_id;
    const wasFavorite = favoriteIds.has(id);
    const base = `/users/${encodeURIComponent(auth.user.user_id)}/favorites`;

    try {
      if (wasFavorite) {
        await auth.authFetch(`${base}/${id}`, { method: "DELETE" });
      } else {
        await auth.authFetch(base, {
          method: "POST",
          body: JSON.stringify({ tmdb_id: id }),
        });
      }
      await auth.refreshUser();
      showToast(
        wasFavorite ? "Removed from favorites." : "Added to favorites.",
        "success"
      );
    } catch (err) {
      showToast(err.message || "Could not update favorites.", "error");
      if (err.status === 401) navigate("/login");
    } finally {
      favoriteBusy.current = false;
    }
  }

  function renderPage() {
    const waiting = auth.initializing;
    
    if (path === "/orders") {
      if (waiting) {
        return (
          <PageMessage text="Restoring your session..." />
        );
      }

      if (!auth.isAuthenticated) {
        return (
          <Redirect
            to="/login"
            navigate={navigate}
            notice="Please sign in to view your orders."
            notify={showToast}
          />
        );
      }

      return (
        <OrderHistoryPage
          auth={auth}
          navigate={navigate}
        />
      );
    }
    
    // Account pages: register / verify / forgot / reset are public,
    // the profile page needs a login.
    if (path.startsWith("/account/")) {
      if (path === "/account/profile") {
        if (waiting) return <PageMessage text="Restoring your session…" />;
        if (!auth.isAuthenticated) {
          return <Redirect to="/login" navigate={navigate}
            notice="Please sign in to view your profile." notify={showToast} />;
        }
      }
      return (
        <AccountPages
          path={path}
          navigate={navigate}
          token={auth.token}
          onPasswordChanged={handlePasswordChanged}
        />
      );
    }

    if (path === "/login") {
      if (waiting) return <PageMessage text="Restoring your session…" />;
      if (auth.isAuthenticated) {
        return <Redirect to={isAdmin ? "/admin" : "/"} navigate={navigate} />;
      }
      return <LoginPage navigate={navigate} loading={auth.loading} onLogin={handleLogin} />;
    }

    if (path === "/admin") {
      if (waiting) return <PageMessage text="Restoring your session…" />;
      if (!auth.isAuthenticated) {
        return <Redirect to="/login" navigate={navigate}
          notice="Please sign in to continue." notify={showToast} />;
      }
      if (!isAdmin) {
        return <Redirect to="/" navigate={navigate}
          notice="That page is for administrators only." notify={showToast} />;
      }
      return <AdminHome user={auth.user} navigate={navigate} onLogout={handleLogout} token={auth.token} />;
    }

    if (path === "/favorites") {
      if (waiting) return <PageMessage text="Restoring your session…" />;
      if (!auth.isAuthenticated) {
        return <Redirect to="/login" navigate={navigate}
          notice="Please sign in to view your favorites." notify={showToast} />;
      }
      return <FavoritesPage auth={auth} navigate={navigate} onToggleFavorite={toggleFavorite} />;
    }

    if (bookingMovie) {
      return (
        <BookingPage
          movie={bookingMovie}
          auth={auth}
          navigate={navigate}
          notify={showToast}
          initialShowtimeId={bookingShowtimeId}
          onBack={() => { setBookingMovie(null); setBookingShowtimeId(null); }}
        />
      );
    }

    return (
      <div className="app">
      <header className="nav">
        <div className="nav-inner">

          <button
            className="brand"
            onClick={() => {
              setSearch("");
              setGenre("All");
              setShowDate("");
              setStatus("Currently Running");
            }}
          >
            <span className="brand-icon">
              <Clapperboard size={19} />
            </span>
            <span>CINEMA</span>
          </button>

          <nav className="nav-links">
            <button
              className={
                status === "Currently Running" &&
                !search && !showDate &&
                genre === "All"
                  ? "active"
                  : ""
              }
              onClick={() => changeStatus("Currently Running")}
            >
              Now Playing
            </button>

            <button
              className={
                status === "Coming Soon" &&
                !search && !showDate &&
                genre === "All"
                  ? "active"
                  : ""
              }
              onClick={() => changeStatus("Coming Soon")}
            >
              Coming Soon
            </button>
          </nav>

          <div className="search-box">
            <Search size={17} />

            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search movies..."
            />

            {search && (
              <button
                className="clear-search"
                onClick={() => setSearch("")}
              >
                <X size={15} />
              </button>
            )}
          </div>

          {!auth.initializing && (
            auth.isAuthenticated ? (
              <div className="nav-user">
                {isAdmin && (
                  <button className="account-navbar-link" type="button"
                    onClick={() => navigate("/admin")}>Admin</button>
                )}
                <button className="account-navbar-link" type="button"
                  onClick={() => navigate("/favorites")}>
                  <Heart size={13} /> Favorites
                </button>
                
                <button className="account-navbar-link" type="button"
                  onClick={() => navigate("/orders")}>
                  <Film size={13} /> Order History
                </button>
                
                <button className="account-navbar-link" type="button"
                  onClick={() => navigate("/account/profile")}>Profile</button>
                
                <button className="account-navbar-link" type="button"
                  onClick={handleLogout}>
                  <LogOut size={13} /> Logout
                </button>
              </div>
            ) : (
              <div className="nav-user">
                <button className="account-navbar-link nav-user-primary" type="button"
                  onClick={() => navigate("/login")}>Sign In</button>
                <button className="account-navbar-link" type="button"
                  onClick={() => navigate("/account/register")}>Create Account</button>
              </div>
            )
          )}
        </div>
      </header>

      <main>

        {!search && !showDate && genre === "All" && featured && (
          <section className="hero">
            <div
              className="hero-backdrop"
              style={{
                backgroundImage: `url(${featured.poster_url})`
              }}
            />

            <div className="hero-overlay" />

            <div className="hero-content">

              <div className="eyebrow">
                <span className="live-dot" />

                {status === "Currently Running"
                  ? "NOW SHOWING"
                  : "COMING SOON"}
              </div>

              <h1>{featured.title}</h1>

              <div className="hero-meta">
                <span className="mpaa-badge">{featured.rating}</span>

                <span>{featured.genre}</span>

                <span>
                  <Clock3 size={15} />
                  2h 10m
                </span>
              </div>

              <p>{featured.description}</p>

              <button
                className="primary-btn"
                onClick={() => setBookingMovie(featured)}
              >
                <CalendarDays size={17} />
                Book Tickets
              </button>

            </div>
          </section>
        )}
          {path === "/" &&
            auth.isAuthenticated &&
            !search &&
            !showDate &&
            genre === "All" && (
            <Recommendations
              auth={auth}
              navigate={navigate}
             />
        )}

        <section className="catalog">

          <div className="section-top">
            <div>
              <p className="section-kicker">
                {search || showDate ? "RESULTS" : "EXPLORE"}
              </p>

              <h2>
                {search || showDate || genre !== "All"
                  ? "Matching movies"
                  : status}
              </h2>
            </div>

            <div className="results-count">
              <Film size={16} />
              {movies.length} movies
            </div>
          </div>

          <div className="filter-row">

            <div className="filter-label">
              <SlidersHorizontal size={16} />
              Genre
            </div>

            {GENRES.map((g) => (
              <button
                key={g}
                className={`filter-chip ${
                  genre === g ? "selected" : ""
                }`}
                onClick={() => {
                  setGenre(g);
                }}
              >
                {g}
              </button>
            ))}

          </div>
          <div className="demo-filter-tools">
            <label htmlFor="cinema-show-date">Show date</label>
            <input id="cinema-show-date" type="date" value={showDate}
              onChange={(event) => setShowDate(event.target.value)} />
            {showDate && <button type="button" className="demo-clear-filter"
              onClick={() => setShowDate("")}>Clear date</button>}
            {(search || genre !== "All" || showDate) &&
              <button type="button" className="demo-clear-filter"
                onClick={() => { setSearch(""); setGenre("All"); setShowDate(""); }}>Reset filters</button>}
          </div>

          {loading ? (
            <div className="movie-grid">

              {Array.from({ length: 6 }).map((_, i) => (
                <div className="skeleton-card" key={i}>
                  <div className="skeleton poster" />
                  <div className="skeleton line" />
                  <div className="skeleton small-line" />
                </div>
              ))}

            </div>

          ) : error ? (

            <div className="empty-state error-state">
              <div className="empty-icon">!</div>

              <h3>API connection failed</h3>

              <p>{error}</p>

              <button
                className="secondary-btn"
                onClick={() => window.location.reload()}
              >
                Retry
              </button>
            </div>

          ) : movies.length === 0 ? (

            <div className="empty-state">
              <div className="empty-icon">
                <Film size={26} />
              </div>

              <h3>No movies found</h3>

              <p>
                Try another title, genre, or category.
              </p>
            </div>

          ) : (

            <div className="movie-grid">

              {movies.map((movie) => (
                <MovieCard
                  key={movie.tmdb_id}
                  movie={movie}
                  onOpen={() => setSelected(movie)}
                  onBook={() => setBookingMovie(movie)}
                  isFavorite={favoriteIds.has(movie.tmdb_id)}
                  signedIn={auth.isAuthenticated}
                  onToggleFavorite={() => toggleFavorite(movie)}
                />
              ))}

            </div>
          )}

        </section>
      </main>

      <footer>
        <div className="footer-inner">
          <span>© 2026 Cinema</span>
          <span>Powered by TMDb data</span>
        </div>
      </footer>

      {selected && (
        <MovieModal
          movie={selected}
          isFavorite={favoriteIds.has(selected.tmdb_id)}
          signedIn={auth.isAuthenticated}
          onToggleFavorite={() => toggleFavorite(selected)}
          onClose={() => setSelected(null)}
          onBook={(showtimeId) => {
            setSelected(null);
            setBookingMovie(selected);
            setBookingShowtimeId(typeof showtimeId === "string" ? showtimeId : null);
          }}
        />
      )}
      </div>
    );
  }

  return (
    <>
      {renderPage()}
      {toast && (
        <div className={`toast toast-${toast.kind}`} role="status">
          {toast.message}
        </div>
      )}
    </>
  );
}


function MovieCard({ movie, onOpen, onBook, isFavorite, signedIn, onToggleFavorite }) {
  return (
    <article className="movie-card">

      <button
        className="poster-wrap"
        onClick={onOpen}
      >
        <img
          src={movie.poster_url}
          alt={movie.title}
        />

        <div className="poster-shade" />

        <span className="rating">{movie.rating}</span>

        <span className="play-circle">
          <Play size={19} fill="currentColor" />
        </span>
      </button>

      <HeartButton
        active={isFavorite}
        signedIn={signedIn}
        onClick={onToggleFavorite}
      />

      <div className="movie-info">

        <h3 title={movie.title}>
          {movie.title}
        </h3>

        <div className="movie-sub">
          <span>{movie.genre}</span>

          <span className="dot">•</span>

          <span>
            {movie.status === "Coming Soon"
              ? "Coming soon"
              : "Now showing"}
          </span>
        </div>

        <button
          className="showtimes-btn"
          onClick={onBook}
        >
          Book Tickets
          <ChevronRight size={15} />
        </button>

      </div>
    </article>
  );
}


function MovieModal({ movie, onClose, onBook, isFavorite, signedIn, onToggleFavorite }) {
  useEffect(() => {
    const handler = (e) => {
      if (e.key === "Escape") onClose();
    };

    window.addEventListener("keydown", handler);

    document.body.style.overflow = "hidden";

    return () => {
      window.removeEventListener("keydown", handler);
      document.body.style.overflow = "";
    };
  }, [onClose]);

  const embedUrl = movie.trailer_url
    ? movie.trailer_url.replace("watch?v=", "embed/")
    : "";

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="modal">

        <button
          className="modal-close"
          onClick={onClose}
        >
          <X size={21} />
        </button>

        <HeartButton
          className="in-modal"
          active={isFavorite}
          signedIn={signedIn}
          onClick={onToggleFavorite}
        />

        <div className="modal-media">

          <img
            src={movie.poster_url}
            alt={movie.title}
          />

          <div className="modal-gradient" />

          <div className="modal-title">
            <p>
              {movie.genre} · {movie.status}
            </p>

            <h2>{movie.title}</h2>
          </div>

        </div>

        <div className="modal-body">

          <div className="detail-meta">

            <span className="mpaa-badge">{movie.rating}</span>

            <span>
              <CalendarDays size={15} />
              {movie.status}
            </span>

          </div>

          <p className="description">
            {movie.description ||
              "No description available."}
          </p>
	{embedUrl && (
            <div className="trailer-embed" style={{ marginTop: "20px" }}>
              <h3 style={{ fontSize: "13px", marginBottom: "10px" }}>Trailer</h3>
              <iframe
                width="100%"
                height="315"
                src={embedUrl}
                title={`${movie.title} Trailer`}
                frameBorder="0"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                referrerPolicy="strict-origin-when-cross-origin"
                allowFullScreen
                style={{ borderRadius: "10px", border: "1px solid #303035" }}
              />
            </div>
          )}

          <div className="showtimes">

            <h3>Upcoming Showtimes</h3>

            <div className="times" style={{ maxHeight: "220px", overflowY: "auto" }}>

              {(movie.showtimes || []).length === 0 && (
                <p className="description">No showtimes scheduled yet.</p>
              )}

              {(movie.showtimes || []).map((st) => (
                <button
                  key={st.showtime_id}
                  onClick={() => onBook(st.showtime_id)}
                >
                  {formatShowtime(st.start_time)}
                </button>
              ))}

            </div>

          </div>

          <button
            className="trailer-btn"
            onClick={() => onBook()}
          >
            <CalendarDays size={16} />
            Continue to Booking
          </button>

        </div>
      </div>
    </div>
  );
}

createRoot(
  document.getElementById("root")
).render(<App />);
