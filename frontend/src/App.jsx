import { useState, useCallback, useEffect } from 'react';
import './index.css';
import { fetchLibrary, fetchTVLibrary } from './api/client';
import { useMovies } from './hooks/useMovies';
import { useSeries } from './hooks/useSeries';
import Layout from './components/Layout';
import LibraryGrid from './components/LibraryGrid';
import SearchBar from './components/SearchBar';
import GenreFilter from './components/GenreFilter';
import MovieGrid from './components/MovieGrid';
import SeriesGrid from './components/SeriesGrid';
import Pagination from './components/Pagination';
import MovieDetail from './components/MovieDetail';
import SeriesDetail from './components/SeriesDetail';
import AdminDashboard from './components/AdminDashboard';
import AdminLogin from './components/AdminLogin';
import Hero from './components/Hero';
import TelegramBanner from './components/TelegramBanner';
import OnboardingModal from './components/OnboardingModal';
import FloatingBackButton from './components/FloatingBackButton';
import { isAuthenticated, logout, setupStorageListener } from './api/adminAuth';
import { translateLibraryName } from './utils/translator';
import useTracking from './hooks/useTracking';


function safeDecode(value) {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

function parseRouteId(rawId) {
  const decoded = safeDecode(rawId);
  return /^\d+$/.test(decoded) ? Number(decoded) : decoded;
}

function parseLocation() {
  const path = window.location.pathname.replace(/^\/+|\/+$/g, '');
  const rawHash = window.location.hash.replace(/^#\/?/, '').replace(/\/+$/, '');

  // Support both /#/admin(/login) and /admin(/login)
  if (rawHash === 'admin/login' || rawHash === 'admin') {
    return { slug: rawHash, itemType: null, itemId: null, useHashAdmin: true };
  }
  if (path === 'admin/login' || path === 'admin') {
    return { slug: path, itemType: null, itemId: null, useHashAdmin: false };
  }

  if (!rawHash) {
    return { slug: null, itemType: null, itemId: null, useHashAdmin: false };
  }

  // TV Series detail: /#/tv/<slug>/series/<id>
  const tvDetailMatch = rawHash.match(/^tv\/([^/]+)\/series\/([^/]+)$/);
  if (tvDetailMatch) {
    return {
      slug: `tv/${safeDecode(tvDetailMatch[1])}`,
      itemType: 'series',
      itemId: parseRouteId(tvDetailMatch[2]),
      useHashAdmin: false,
    };
  }

  // TV Series library: /#/tv/<slug>
  if (rawHash.startsWith('tv/')) {
    const tvSlug = rawHash.slice(3);
    if (tvSlug) {
      return {
        slug: `tv/${safeDecode(tvSlug)}`,
        itemType: null,
        itemId: null,
        useHashAdmin: false,
      };
    }
  }

  // Movie detail: /#/<slug>/movie/<id>
  const movieDetailMatch = rawHash.match(/^([^/]+)\/movie\/([^/]+)$/);
  if (movieDetailMatch) {
    return {
      slug: safeDecode(movieDetailMatch[1]),
      itemType: 'movie',
      itemId: parseRouteId(movieDetailMatch[2]),
      useHashAdmin: false,
    };
  }

  // Movie library: /#/<slug>
  return {
    slug: safeDecode(rawHash),
    itemType: null,
    itemId: null,
    useHashAdmin: false,
  };
}

function buildRouteUrl(route) {
  if (!route || !route.slug) return '/';
  if (route.slug === 'admin' || route.slug === 'admin/login') {
    return route.useHashAdmin ? `/#/${route.slug}` : `/${route.slug}`;
  }
  if (route.slug.startsWith('tv/')) {
    const tvSlug = encodeURIComponent(route.slug.slice(3));
    if (route.itemType === 'series' && route.itemId !== null && route.itemId !== undefined) {
      return `/#/tv/${tvSlug}/series/${encodeURIComponent(String(route.itemId))}`;
    }
    return `/#/tv/${tvSlug}`;
  }
  const movieSlug = encodeURIComponent(route.slug);
  if (route.itemType === 'movie' && route.itemId !== null && route.itemId !== undefined) {
    return `/#/${movieSlug}/movie/${encodeURIComponent(String(route.itemId))}`;
  }
  return `/#/${movieSlug}`;
}

function isSameRoute(a, b) {
  return (
    a.slug === b.slug &&
    a.itemType === b.itemType &&
    a.itemId === b.itemId &&
    Boolean(a.useHashAdmin) === Boolean(b.useHashAdmin)
  );
}


function App() {
  useTracking();
  const [route, setRoute] = useState(() => parseLocation());
  const selectedSlug = route.slug;
  const [libraryInfo, setLibraryInfo] = useState(null);
  const [tvLibraryInfo, setTvLibraryInfo] = useState(null);
  const [loadingInfo, setLoadingInfo] = useState(false);

  const navigate = useCallback((nextRoute, { replace = false, historyKind = null } = {}) => {
    const url = buildRouteUrl(nextRoute);
    const currentUrl = window.location.pathname + window.location.hash;
    if (url !== currentUrl) {
      const state = {
        appNav: true,
        kind: historyKind,
        slug: nextRoute.slug,
        itemType: nextRoute.itemType,
        itemId: nextRoute.itemId,
      };
      if (replace) {
        window.history.replaceState(state, '', url);
      } else {
        window.history.pushState(state, '', url);
      }
    }
    setRoute((prev) => (isSameRoute(prev, nextRoute) ? prev : nextRoute));
  }, []);

  // Localization state
  const [lang, setLang] = useState(() => localStorage.getItem('lang') || 'ar');
  const handleToggleLang = useCallback(() => {
    setLang((prev) => {
      const next = prev === 'en' ? 'ar' : 'en';
      localStorage.setItem('lang', next);
      return next;
    });
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
  }, [lang]);

  // Cross-tab logout synchronization
  useEffect(() => {
    return setupStorageListener(() => {
      navigate(
        { slug: 'admin/login', itemType: null, itemId: null, useHashAdmin: true },
        { replace: true }
      );
    });
  }, [navigate]);

  // Redirect unauthenticated access to admin dashboard cleanly
  useEffect(() => {
    if (selectedSlug === 'admin' && !isAuthenticated()) {
      navigate(
        { slug: 'admin/login', itemType: null, itemId: null, useHashAdmin: route.useHashAdmin },
        { replace: true }
      );
    }
  }, [selectedSlug, route.useHashAdmin, navigate]);

  // Load library info when slug changes (modal open/close keeps library mounted)
  useEffect(() => {
    if (!selectedSlug || selectedSlug === 'admin' || selectedSlug === 'admin/login') {
      setLibraryInfo(null);
      setTvLibraryInfo(null);
      setLoadingInfo(false);
      return;
    }

    let cancelled = false;
    setLoadingInfo(true);
    if (selectedSlug.startsWith('tv/')) {
      const tvSlug = selectedSlug.replace('tv/', '');
      fetchTVLibrary(tvSlug)
        .then((data) => {
          if (cancelled) return;
          setTvLibraryInfo(data);
          setLibraryInfo(null);
          setLoadingInfo(false);
        })
        .catch(() => {
          if (cancelled) return;
          setTvLibraryInfo(null);
          setLoadingInfo(false);
        });
    } else {
      fetchLibrary(selectedSlug)
        .then((data) => {
          if (cancelled) return;
          setLibraryInfo(data);
          setTvLibraryInfo(null);
          setLoadingInfo(false);
        })
        .catch(() => {
          if (cancelled) return;
          setLibraryInfo(null);
          setLoadingInfo(false);
        });
    }
    return () => {
      cancelled = true;
    };
  }, [selectedSlug]);

  // Handle browser back/forward and hash changes
  useEffect(() => {
    const handleLocationChange = () => {
      const next = parseLocation();
      setRoute((prev) => (isSameRoute(prev, next) ? prev : next));
    };
    window.addEventListener('hashchange', handleLocationChange);
    window.addEventListener('popstate', handleLocationChange);
    return () => {
      window.removeEventListener('hashchange', handleLocationChange);
      window.removeEventListener('popstate', handleLocationChange);
    };
  }, []);

  const libraryId = libraryInfo?.id ?? null;

  const handleSelectLibrary = useCallback((slug) => {
    navigate({ slug, itemType: null, itemId: null, useHashAdmin: false }, { historyKind: 'library' });
  }, [navigate]);

  const handleOpenMovie = useCallback((movieId) => {
    if (!selectedSlug) return;
    navigate(
      { slug: selectedSlug, itemType: 'movie', itemId: movieId, useHashAdmin: false },
      { historyKind: 'detail' }
    );
  }, [navigate, selectedSlug]);

  const handleOpenSeries = useCallback((seriesId) => {
    if (!selectedSlug) return;
    navigate(
      { slug: selectedSlug, itemType: 'series', itemId: seriesId, useHashAdmin: false },
      { historyKind: 'detail' }
    );
  }, [navigate, selectedSlug]);

  const handleCloseDetail = useCallback(() => {
    if (!selectedSlug) return;
    if (window.history.state?.appNav && window.history.state?.kind === 'detail') {
      window.history.back();
    } else {
      navigate(
        { slug: selectedSlug, itemType: null, itemId: null, useHashAdmin: false },
        { replace: true }
      );
    }
  }, [navigate, selectedSlug]);

  const handleBackToLibraries = useCallback(() => {
    if (window.history.state?.appNav && window.history.state?.kind === 'library') {
      window.history.back();
    } else {
      navigate(
        { slug: null, itemType: null, itemId: null, useHashAdmin: false },
        { replace: true }
      );
    }
  }, [navigate]);

  // Admin login page
  if (selectedSlug === 'admin/login') {
    return (
      <Layout onBackToLibraries={handleBackToLibraries} lang={lang} onToggleLang={handleToggleLang} showSupport={false}>
        <AdminLogin
          lang={lang}
          onLoginSuccess={() =>
            navigate(
              { slug: 'admin', itemType: null, itemId: null, useHashAdmin: route.useHashAdmin },
              { replace: true }
            )
          }
          onBack={handleBackToLibraries}
        />
      </Layout>
    );
  }

  // Admin dashboard
  if (selectedSlug === 'admin') {
    if (!isAuthenticated()) {
      return null;
    }
    return (
      <Layout onBackToLibraries={handleBackToLibraries} lang={lang} onToggleLang={handleToggleLang} showSupport={false}>
        <AdminDashboard
          onBack={handleBackToLibraries}
          onLogout={() => {
            logout();
            navigate(
              { slug: 'admin/login', itemType: null, itemId: null, useHashAdmin: route.useHashAdmin },
              { replace: true }
            );
          }}
          lang={lang}
        />
      </Layout>
    );
  }

  // Landing page: library grid
  if (!selectedSlug) {
    return (
      <Layout
        onBackToLibraries={handleBackToLibraries}
        lang={lang}
        onToggleLang={handleToggleLang}
        hero={<Hero lang={lang} onSelectLibrary={handleSelectLibrary} />}
      >
        <LibraryGrid onSelectLibrary={handleSelectLibrary} lang={lang} />
      </Layout>
    );
  }

  // TV Series Library View
  if (selectedSlug.startsWith('tv/')) {
    if (loadingInfo || !tvLibraryInfo) {
      return (
        <Layout onBackToLibraries={handleBackToLibraries} lang={lang} onToggleLang={handleToggleLang}>
          <div className="loading-spinner"><div className="spinner" /></div>
        </Layout>
      );
    }
    return (
      <SeriesView
        libraryId={tvLibraryInfo.id}
        libraryName={lang === 'en' && tvLibraryInfo?.name_en ? tvLibraryInfo.name_en : tvLibraryInfo?.name}
        telegramChannel={tvLibraryInfo.telegram_channel}
        isActive={tvLibraryInfo?.is_active}
        selectedSeriesId={route.itemType === 'series' ? route.itemId : null}
        onOpenSeries={handleOpenSeries}
        onCloseDetail={handleCloseDetail}
        onBackToLibraries={handleBackToLibraries}
        lang={lang}
        onToggleLang={handleToggleLang}
      />
    );
  }

  // Loading library metadata
  if (loadingInfo || !libraryInfo || libraryInfo.slug !== selectedSlug) {
    return (
      <Layout onBackToLibraries={handleBackToLibraries} lang={lang} onToggleLang={handleToggleLang}>
        <div className="loading-spinner">
          <div className="spinner" />
        </div>
      </Layout>
    );
  }

  // Movie Library View
  return (
    <LibraryView
      libraryId={libraryId}
      libraryName={lang === 'en' && libraryInfo?.name_en ? libraryInfo.name_en : libraryInfo?.name}
      telegramChannel={libraryInfo?.telegram_channel}
      isActive={libraryInfo?.is_active}
      selectedMovieId={route.itemType === 'movie' ? route.itemId : null}
      onOpenMovie={handleOpenMovie}
      onCloseDetail={handleCloseDetail}
      onBackToLibraries={handleBackToLibraries}
      lang={lang}
      onToggleLang={handleToggleLang}
    />
  );
}


function LibraryView({
  libraryId,
  libraryName,
  telegramChannel,
  isActive,
  selectedMovieId,
  onOpenMovie,
  onCloseDetail,
  onBackToLibraries,
  lang,
  onToggleLang,
}) {
  const {
    movies,
    total,
    page,
    setPage,
    totalPages,
    loading,
    error,
    search,
    setSearch,
    genre,
    setGenre,
    genres,
    sortBy,
    setSortBy,
  } = useMovies(libraryId);

  const isAr = lang === 'ar';

  return (
    <Layout libraryName={null} onBackToLibraries={onBackToLibraries} lang={lang} onToggleLang={onToggleLang}>
      {isActive !== false && <TelegramBanner telegramChannel={telegramChannel} lang={lang} />}
      {isActive !== false && <OnboardingModal libraryId={libraryId} telegramChannel={telegramChannel} lang={lang} />}
      <div className="library-view-header">
        <button className="library-back-btn" onClick={onBackToLibraries}>
          <span className="arrow">{isAr ? '←' : '←'}</span>
          <span className="text">{isAr ? 'العودة للمكتبات' : 'Back to Libraries'}</span>
        </button>
        <h1 className="library-title">{libraryName}</h1>
      </div>

      {isActive === false ? (
        <div className="library-maintenance-notice">
          <div className="maintenance-notice-icon">⚠️</div>
          <h2>{isAr ? 'المكتبة غير متاحة حالياً' : 'Library Temporarily Unavailable'}</h2>
          <p>
            {isAr
              ? 'هذه المكتبة غير متاحة حالياً بينما نقوم بتحديث قناة تيليجرام. يرجى تجربة مكتبة أخرى.'
              : 'This library is temporarily unavailable while we update the Telegram channel. Please try another library.'}
          </p>
          <button className="library-back-btn" onClick={onBackToLibraries} style={{ marginTop: '1rem', display: 'inline-flex' }}>
            <span className="arrow">{isAr ? '←' : '←'}</span>
            <span className="text">{isAr ? 'العودة للمكتبات الرئيسية' : 'Back to Libraries'}</span>
          </button>
        </div>
      ) : (
        <>
          <SearchBar
            search={search}
            onSearchChange={setSearch}
            sortBy={sortBy}
            onSortByChange={setSortBy}
            lang={lang}
          />
          <GenreFilter genres={genres} activeGenre={genre} onToggle={setGenre} lang={lang} />
          <MovieGrid
            movies={movies}
            loading={loading}
            error={error}
            onMovieClick={onOpenMovie}
            lang={lang}
          />
          <Pagination
            page={page}
            totalPages={totalPages}
            total={total}
            onPageChange={setPage}
            lang={lang}
          />
          {selectedMovieId !== null && (
            <MovieDetail movieId={selectedMovieId} onClose={onCloseDetail} lang={lang} />
          )}
        </>
      )}
      <FloatingBackButton onClick={selectedMovieId !== null ? onCloseDetail : onBackToLibraries} lang={lang} />
    </Layout>
  );
}


function SeriesView({
  libraryId,
  libraryName,
  telegramChannel,
  isActive,
  selectedSeriesId,
  onOpenSeries,
  onCloseDetail,
  onBackToLibraries,
  lang,
  onToggleLang,
}) {
  const {
    series,
    total,
    page,
    setPage,
    totalPages,
    loading,
    error,
    search,
    setSearch,
    genre,
    setGenre,
    genres,
    sortBy,
    setSortBy,
  } = useSeries(libraryId);

  const isAr = lang === 'ar';

  return (
    <Layout libraryName={null} onBackToLibraries={onBackToLibraries} lang={lang} onToggleLang={onToggleLang}>
      {isActive !== false && telegramChannel && <TelegramBanner telegramChannel={telegramChannel} lang={lang} />}
      <div className="library-view-header">
        <button className="library-back-btn" onClick={onBackToLibraries}>
          <span className="arrow">{isAr ? '←' : '←'}</span>
          <span className="text">{isAr ? 'العودة للمكتبات' : 'Back to Libraries'}</span>
        </button>
        <h1 className="library-title series-section-title">
          <span className="series-title-icon">📺</span>
          {libraryName || (isAr ? 'المسلسلات' : 'TV Series')}
        </h1>
      </div>

      {isActive === false ? (
        <div className="library-maintenance-notice">
          <div className="maintenance-notice-icon">⚠️</div>
          <h2>{isAr ? 'المكتبة غير متاحة حالياً' : 'Library Temporarily Unavailable'}</h2>
          <p>
            {isAr
              ? 'هذه المكتبة غير متاحة حالياً بينما نقوم بتحديث قناة تيليجرام. يرجى تجربة مكتبة أخرى.'
              : 'This library is temporarily unavailable while we update the Telegram channel. Please try another library.'}
          </p>
          <button className="library-back-btn" onClick={onBackToLibraries} style={{ marginTop: '1rem', display: 'inline-flex' }}>
            <span className="arrow">{isAr ? '←' : '←'}</span>
            <span className="text">{isAr ? 'العودة للمكتبات الرئيسية' : 'Back to Libraries'}</span>
          </button>
        </div>
      ) : (
        <>
          <SearchBar
            search={search}
            onSearchChange={setSearch}
            sortBy={sortBy}
            onSortByChange={setSortBy}
            placeholder={isAr ? 'ابحث عن مسلسلات…' : 'Search series…'}
            lang={lang}
          />
          <GenreFilter genres={genres} activeGenre={genre} onToggle={setGenre} lang={lang} />
          <SeriesGrid
            series={series}
            loading={loading}
            error={error}
            onSeriesClick={onOpenSeries}
            lang={lang}
          />
          <Pagination
            page={page}
            totalPages={totalPages}
            total={total}
            onPageChange={setPage}
            lang={lang}
          />
          {selectedSeriesId !== null && (
            <SeriesDetail seriesId={selectedSeriesId} onClose={onCloseDetail} lang={lang} />
          )}
        </>
      )}
      <FloatingBackButton onClick={selectedSeriesId !== null ? onCloseDetail : onBackToLibraries} lang={lang} />
    </Layout>
  );
}

export default App;
