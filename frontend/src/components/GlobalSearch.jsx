import { useState, useEffect, useRef } from 'react';
import { globalSearch, formatImageUrl } from '../api/client';
import Pagination from './Pagination';
import MovieDetail from './MovieDetail';
import SeriesDetail from './SeriesDetail';

const FILTER_OPTIONS = [
  { key: 'all', ar: 'الكل', en: 'All' },
  { key: 'movie', ar: 'أفلام', en: 'Movies' },
  { key: 'series', ar: 'مسلسلات', en: 'Series' },
];

export default function GlobalSearch({ lang = 'ar', onActiveChange }) {
  const isAr = lang === 'ar';
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [mediaType, setMediaType] = useState('all');
  const [page, setPage] = useState(1);
  const [results, setResults] = useState([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [counts, setCounts] = useState({ all: 0, movie: 0, series: 0 });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selectedItem, setSelectedItem] = useState(null);
  const timerRef = useRef(null);

  const rawTrimmed = query.trim();
  const trimmedQuery = debouncedQuery.trim();
  const isActive = rawTrimmed.length > 0;
  const isPending = isActive && rawTrimmed !== trimmedQuery;
  const isLoading = loading || isPending;

  useEffect(() => {
    if (onActiveChange) {
      onActiveChange(isActive);
    }
  }, [isActive, onActiveChange]);

  useEffect(() => {
    clearTimeout(timerRef.current);
    const nextTrimmed = query.trim();
    if (!nextTrimmed) {
      setDebouncedQuery('');
      setResults([]);
      setTotal(0);
      setTotalPages(0);
      setCounts({ all: 0, movie: 0, series: 0 });
      setError(null);
      setLoading(false);
      setPage(1);
      return;
    }

    timerRef.current = setTimeout(() => {
      setDebouncedQuery(nextTrimmed);
      setPage(1);
    }, 300);

    return () => clearTimeout(timerRef.current);
  }, [query]);

  useEffect(() => {
    if (!trimmedQuery) return;

    let cancelled = false;
    setLoading(true);
    setError(null);

    globalSearch({ q: trimmedQuery, type: mediaType, page, pageSize: 24 })
      .then((data) => {
        if (cancelled) return;
        setResults(data.items || []);
        setTotal(data.total || 0);
        setTotalPages(data.total_pages || 0);
        setCounts(data.counts || { all: 0, movie: 0, series: 0 });
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [trimmedQuery, mediaType, page]);

  const handleSubmit = (e) => {
    e.preventDefault();
    clearTimeout(timerRef.current);
    const nextTrimmed = query.trim();
    setDebouncedQuery(nextTrimmed);
    setPage(1);
  };

  const handleClear = () => {
    clearTimeout(timerRef.current);
    setQuery('');
    setDebouncedQuery('');
    setPage(1);
    setSelectedItem(null);
  };

  const handleFilterChange = (nextType) => {
    setMediaType(nextType);
    setPage(1);
  };

  const resultLabel = isAr ? 'نتيجة' : (total === 1 ? 'result' : 'results');

  return (
    <section className="global-search-section" id="global-search" aria-label={isAr ? 'البحث الشامل' : 'Global Search'}>
      <form className="global-search-bar" onSubmit={handleSubmit}>
        <div className="search-input-wrapper global-search-input-wrap">
          <span className="search-icon global-search-icon" aria-hidden="true">🔍</span>
          <input
            id="global-search-input"
            className="search-input global-search-input"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={
              isAr
                ? 'ابحث في جميع الأفلام والمسلسلات عبر كل المكتبات…'
                : 'Search all movies & series across all libraries…'
            }
            autoComplete="off"
          />
          {query && (
            <button
              type="button"
              className="global-search-clear-btn"
              onClick={handleClear}
              aria-label={isAr ? 'مسح البحث' : 'Clear search'}
            >
              ✕
            </button>
          )}
        </div>

        <div className="global-search-filters" role="group" aria-label={isAr ? 'فلترة النوع' : 'Filter by type'}>
          {FILTER_OPTIONS.map((opt) => {
            const countValue = counts[opt.key] ?? 0;
            const active = mediaType === opt.key;
            return (
              <button
                key={opt.key}
                type="button"
                id={`global-filter-${opt.key}`}
                className={`global-filter-btn ${active ? 'active' : ''} ${opt.key === 'series' ? 'is-series' : opt.key === 'movie' ? 'is-movie' : ''}`}
                onClick={() => handleFilterChange(opt.key)}
                aria-pressed={active}
              >
                <span>{isAr ? opt.ar : opt.en}</span>
                {isActive && !isLoading && (
                  <span className="global-filter-count">{countValue}</span>
                )}
              </button>
            );
          })}
        </div>
      </form>

      {isActive && (
        <div className="global-search-results">
          <div className="global-search-results-header">
            <h2 className="global-search-results-title">
              {isAr ? 'نتائج البحث الشامل' : 'Global Search Results'}
            </h2>
            {!isLoading && !error && (
              <span className="global-search-results-meta">
                {total.toLocaleString()} {resultLabel}
              </span>
            )}
          </div>

          {error && !isPending && (
            <div className="error-banner" id="global-search-error">
              ⚠ {error}
            </div>
          )}

          {isLoading && (
            <div className="loading-spinner" id="global-search-loading">
              <div className="spinner" />
            </div>
          )}

          {!isLoading && !error && results.length === 0 && (
            <div className="empty-state" id="global-search-empty">
              <div className="empty-state-icon">🔎</div>
              <div className="empty-state-text">
                {isAr ? 'لم يتم العثور على نتائج مطابقة' : 'No matching titles found'}
              </div>
              <div className="empty-state-sub">
                {isAr
                  ? 'جرّب اسماً آخر أو غيّر نوع الفلتر (الكل / أفلام / مسلسلات)'
                  : 'Try another title or switch the filter (All / Movies / Series)'}
              </div>
            </div>
          )}

          {!isLoading && !error && results.length > 0 && (
            <>
              <div className="movie-grid" id="global-search-grid">
                {results.map((item) => {
                  const isSeries = item.media_type === 'series';
                  const year = item.release_date ? item.release_date.slice(0, 4) : null;
                  const rating = item.vote_average != null ? item.vote_average.toFixed(1) : null;
                  const typeLabel = isSeries ? (isAr ? 'مسلسل' : 'Series') : (isAr ? 'فيلم' : 'Movie');

                  return (
                    <div
                      key={item.group_key}
                      className={`movie-card global-search-card ${isSeries ? 'series-card' : ''}`}
                      onClick={() => setSelectedItem(item)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setSelectedItem(item);
                        }
                      }}
                    >
                      {item.poster_url ? (
                        <img
                          className="movie-card-poster"
                          src={formatImageUrl(item.poster_url)}
                          alt={item.title}
                          loading="lazy"
                        />
                      ) : (
                        <div className="movie-card-no-poster" aria-label={isAr ? 'الملصق غير متوفر' : 'No poster available'}>
                          <span className="no-poster-text">{item.title}</span>
                        </div>
                      )}

                      <span className={`search-type-badge ${isSeries ? 'is-series' : 'is-movie'}`}>
                        {typeLabel}
                      </span>

                      {rating && (
                        <div className="movie-card-rating-badge">
                          ★ {rating}
                        </div>
                      )}

                      <div className="movie-card-overlay">
                        <div className="movie-card-title">{item.title}</div>
                        <div className="movie-card-meta">
                          {year && <span className="movie-card-year">{year}</span>}
                          {!isSeries && item.runtime && (
                            <span>{item.runtime} {isAr ? 'دقيقة' : 'min'}</span>
                          )}
                          {isSeries && item.number_of_seasons && (
                            <span>
                              {item.number_of_seasons}{' '}
                              {isAr ? 'مواسم' : (item.number_of_seasons === 1 ? 'Season' : 'Seasons')}
                            </span>
                          )}
                          {item.source_count > 1 && (
                            <span className="search-sources-count-pill">
                              {item.source_count} {isAr ? 'مصادر' : 'sources'}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              <Pagination
                page={page}
                totalPages={totalPages}
                total={total}
                onPageChange={setPage}
                lang={lang}
                itemLabel={resultLabel}
              />
            </>
          )}
        </div>
      )}

      {selectedItem && selectedItem.media_type === 'movie' && (
        <MovieDetail
          movieId={selectedItem.primary_id}
          sources={selectedItem.sources}
          onClose={() => setSelectedItem(null)}
          lang={lang}
        />
      )}

      {selectedItem && selectedItem.media_type === 'series' && (
        <SeriesDetail
          seriesId={selectedItem.primary_id}
          sources={selectedItem.sources}
          onClose={() => setSelectedItem(null)}
          lang={lang}
        />
      )}
    </section>
  );
}
