import { useState, useEffect } from 'react';
import { fetchFeaturedTVSeries, formatImageUrl } from '../api/client';
import { translateLibraryName } from '../utils/translator';
import { formatTelegramUrl } from './TelegramBanner';

export default function FeaturedSeriesSection({ lang = 'en' }) {
  const [featuredItems, setFeaturedItems] = useState([]);
  const [loading, setLoading] = useState(true);

  const isAr = lang === 'ar';

  useEffect(() => {
    fetchFeaturedTVSeries()
      .then((res) => {
        setFeaturedItems(res.items || []);
      })
      .catch((err) => {
        console.error('Failed to load featured TV series:', err);
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading || featuredItems.length === 0) {
    return null;
  }

  return (
    <div className="featured-series-section">
      <div className="featured-section-header">
        <h2 className="featured-section-title">
          <span style={{ marginInlineEnd: '0.5rem' }}>🔥</span>
          {isAr ? 'مسلسلات مميزة وشائعة' : 'Featured & Trending Series'}
        </h2>
        <p className="featured-section-sub">
          {isAr
            ? 'تصفح أحدث وأكثر المسلسلات مشاهدة على تيليجرام'
            : 'Browse the latest and most popular series currently airing on Telegram'}
        </p>
      </div>

      <div className="featured-series-grid">
        {featuredItems.map((item) => {
          const channelUrl = formatTelegramUrl(item.telegram_channel_link);
          const rawCategory = (item.category || '').trim();
          const normalizedCategory = rawCategory.toLowerCase();
          const isTrending = normalizedCategory === 'trending' || rawCategory === 'شائع';
          const isAiring =
            normalizedCategory === 'currently airing' ||
            normalizedCategory === 'now showing' ||
            normalizedCategory === 'airing' ||
            rawCategory === 'يعرض حالياً' ||
            rawCategory === 'يُعرض الآن';
          const isPopular = normalizedCategory === 'popular' || rawCategory === 'الأكثر مشاهدة';

          const badgeModifier = isTrending
            ? 'is-trending'
            : isAiring
              ? 'is-airing'
              : isPopular
                ? 'is-popular'
                : '';

          const categoryText = isAr
            ? (isTrending ? 'شائع' : isPopular ? 'الأكثر مشاهدة' : isAiring ? 'يُعرض الآن' : rawCategory)
            : rawCategory;

          return (
            <div key={item.id} className="featured-card">
              <div className="featured-card-poster-wrap">
                {item.poster_url ? (
                  <img
                    src={formatImageUrl(item.poster_url)}
                    alt={item.title}
                    className="featured-card-poster"
                    loading="lazy"
                  />
                ) : (
                  <div className="movie-card-no-poster">
                    <span className="no-poster-text">{item.title}</span>
                  </div>
                )}
                {categoryText && (
                  <div className={`featured-category-badge ${badgeModifier}`}>
                    {isAiring ? (
                      <span className="featured-badge-dot" aria-hidden="true" />
                    ) : (
                      <span className="featured-badge-icon" aria-hidden="true">
                        {isPopular ? '★' : '⚡'}
                      </span>
                    )}
                    <span className="featured-badge-text">{categoryText}</span>
                  </div>
                )}
              </div>

              <div className="featured-card-content">
                <h3 className="featured-card-title">
                  {translateLibraryName(item.title, lang)}
                </h3>
                {item.description && (
                  <p className="featured-card-desc">{item.description}</p>
                )}
                <a
                  href={channelUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="featured-watch-btn"
                >
                  <span>🚀</span>
                  <span>{isAr ? 'شاهد على تيليجرام' : 'Watch on Telegram'}</span>
                </a>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
