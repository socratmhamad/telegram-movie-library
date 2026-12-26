import { TelegramIcon, formatTelegramUrl } from './TelegramBanner';

export default function WatchSourcesList({ sources = [], mediaType = 'movie', lang = 'ar' }) {
  if (!sources || sources.length === 0) return null;

  const isAr = lang === 'ar';
  const isSeries = mediaType === 'series';

  // Ensure free libraries always appear first, may-require-stars libraries at the bottom
  const sortedSources = [...sources].sort((a, b) => {
    const starsDiff = (a.requires_stars ? 1 : 0) - (b.requires_stars ? 1 : 0);
    if (starsDiff !== 0) return starsDiff;
    const orderDiff = (a.display_order ?? 0) - (b.display_order ?? 0);
    if (orderDiff !== 0) return orderDiff;
    return (a.library_id ?? 0) - (b.library_id ?? 0);
  });

  return (
    <section className="watch-sources-section" aria-label={isAr ? 'مصادر المشاهدة المتاحة' : 'Available Watch Sources'}>
      <h2 className="modal-section-title watch-sources-title">
        {isAr ? 'مصادر المشاهدة المتاحة' : 'Available Watch Sources'}
      </h2>

      <p className="watch-sources-note">
        {isAr
          ? 'ملاحظة: إذا ظهرت رسالة «القناة خاصة»، اضغط على انضمام للمكتبة أولاً ثم مشاهدة.'
          : 'Note: If you see a "Private channel" message, click Join first, then Watch.'}
      </p>

      <div className="watch-sources-list">
        {sortedSources.map((src) => {
          const libName =
            lang === 'en' && src.library_name_en ? src.library_name_en : src.library_name;
          const joinUrl = src.library_channel_url ? formatTelegramUrl(src.library_channel_url) : null;
          const watchUrl = src.watch_url || null;

          return (
            <div className="source-row" key={`${src.library_id}-${src.item_id}`}>
              <div className="source-row-info">
                <span className="source-library-name">{libName}</span>
                {src.requires_stars && (
                  <span className="source-stars-badge">
                    {isAr ? '(قد يتطلب نجوم)' : '(May require stars)'}
                  </span>
                )}
              </div>

              <div className="source-row-actions">
                {joinUrl && (
                  <a
                    className="source-join-btn"
                    href={joinUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    <TelegramIcon size={14} />
                    <span>{isAr ? 'انضمام' : 'Join'}</span>
                  </a>
                )}
                {watchUrl ? (
                  <a
                    className={`source-watch-btn ${isSeries ? 'is-series' : 'is-movie'}`}
                    href={watchUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    <span>{isAr ? 'مشاهدة' : 'Watch'}</span>
                    <span className="source-watch-play" aria-hidden="true">▶</span>
                  </a>
                ) : (
                  <span className="source-watch-btn is-unavailable" aria-disabled="true">
                    {isAr ? 'غير متوفر' : 'Unavailable'}
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
