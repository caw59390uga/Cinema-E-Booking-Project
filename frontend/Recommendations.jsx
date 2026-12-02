
import React, { useEffect, useState } from "react";

export default function Recommendations({
  auth,
  navigate
}) {
  const { authFetch } = auth;

  const [movies, setMovies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    setLoading(true);
    setError("");
    setMovies([]);

    authFetch("/recommendations", {
      signal: controller.signal
    })
      .then((data) => {
        if (active) {
          setMovies(data.recommendations || []);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err.message);
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [authFetch, retry]);

  return (
    <section className="catalog">
      <div className="section-top">
        <div>
          <p className="section-kicker">
            PERSONALIZED PICKS
          </p>

          <h2>Recommended for you</h2>
        </div>
      </div>

      {loading && (
        <div role="status">
          <p>Finding movies you might enjoy...</p>

          <div className="movie-grid">
            {Array.from({ length: 3 }).map((_, i) => (
              <div className="skeleton-card" key={i}>
                <div className="skeleton poster" />
                <div className="skeleton line" />
                <div className="skeleton small-line" />
              </div>
            ))}
          </div>
        </div>
      )}

      {!loading && error && (
        <div role="alert">
          <p>{error}</p>

          <button
            className="secondary-btn"
            onClick={() => setRetry((n) => n + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && movies.length === 0 && (
        <p>No recommendations available right now.</p>
      )}

      {!loading && !error && (
        <div className="movie-grid">
          {movies.map((movie) => (
            <article
              className="movie-card"
              key={movie.tmdb_id}
            >
              <div className="poster-wrap">
                {movie.poster_url && (
                  <img
                    src={movie.poster_url}
                    alt={movie.title}
                  />
                )}
              </div>

              <div className="movie-info">
                <h3>{movie.title}</h3>

                <p>{movie.status}</p>

                <p className="recommendation-reason">
                  {movie.reason}
                </p>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
