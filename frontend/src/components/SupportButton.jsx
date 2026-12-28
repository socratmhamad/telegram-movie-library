import { useState, useEffect } from 'react';
import { fetchPublicSettings } from '../api/client';

function isSafeHttpUrl(url) {
  if (!url || typeof url !== 'string') return false;
  const trimmed = url.trim();
  return /^https?:\/\/.+/i.test(trimmed);
}

function SupportHeadsetIcon({ size = 24 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M3 18v-6a9 9 0 0 1 18 0v6" />
      <path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3v5Z" />
      <path d="M3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3v5Z" />
    </svg>
  );
}

export default function SupportButton({ lang = 'ar', supportUrl: supportUrlProp }) {
  const isControlled = supportUrlProp !== undefined;
  const [internalUrl, setInternalUrl] = useState('');
  const [isOpen, setIsOpen] = useState(false);

  const isAr = lang === 'ar';
  const rawUrl = isControlled ? supportUrlProp : internalUrl;
  const trimmedUrl = (rawUrl || '').trim();
  const supportUrl = isSafeHttpUrl(trimmedUrl) ? trimmedUrl : '';

  useEffect(() => {
    if (isControlled) return undefined;
    let cancelled = false;
    fetchPublicSettings()
      .then((data) => {
        if (cancelled) return;
        const url = (data?.support_url || '').trim();
        setInternalUrl(isSafeHttpUrl(url) ? url : '');
      })
      .catch(() => {
        // Keep button hidden if settings cannot be loaded
      });

    const handleSettingsUpdated = (e) => {
      const nextUrl = (e?.detail?.support_url || '').trim();
      setInternalUrl(isSafeHttpUrl(nextUrl) ? nextUrl : '');
    };
    window.addEventListener('site-settings-updated', handleSettingsUpdated);

    return () => {
      cancelled = true;
      window.removeEventListener('site-settings-updated', handleSettingsUpdated);
    };
  }, [isControlled]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') setIsOpen(false);
    };
    window.addEventListener('keydown', handleKeyDown);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = prevOverflow;
    };
  }, [isOpen]);

  if (!supportUrl) return null;

  return (
    <>
      <button
        type="button"
        className="support-fab"
        id="support-fab-btn"
        onClick={() => setIsOpen(true)}
        aria-label={isAr ? 'الدعم التقني' : 'Technical Support'}
        aria-haspopup="dialog"
        aria-expanded={isOpen}
      >
        <SupportHeadsetIcon size={24} />
        <span className="support-fab-tooltip" aria-hidden="true">
          {isAr ? 'الدعم التقني' : 'Technical Support'}
        </span>
      </button>

      {isOpen && (
        <div
          className="support-modal-overlay"
          id="support-modal"
          onClick={(e) => {
            if (e.target === e.currentTarget) setIsOpen(false);
          }}
        >
          <div
            className="support-modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="support-modal-title"
            dir={isAr ? 'rtl' : 'ltr'}
          >
            <button
              type="button"
              className="support-modal-close"
              onClick={() => setIsOpen(false)}
              aria-label={isAr ? 'إغلاق' : 'Close'}
            >
              ✕
            </button>

            <div className="support-modal-icon">
              <SupportHeadsetIcon size={28} />
            </div>

            <h2 className="support-modal-title" id="support-modal-title">
              {isAr ? 'الدعم التقني' : 'Technical Support'}
            </h2>

            <p className="support-modal-message">
              {isAr
                ? 'إذا واجهت أي مشكلة في الموقع، أو وجدت رابط فيلم أو مسلسل لا يعمل أو قناة محظورة، يرجى التواصل معنا وسنقوم بمتابعة المشكلة في أقرب وقت.'
                : 'If you encounter any issue on the site, or find a broken movie/series link or a banned channel, please contact us and we will follow up as soon as possible.'}
            </p>

            <a
              href={supportUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="support-modal-cta"
              id="support-contact-btn"
              onClick={() => setIsOpen(false)}
            >
              <SupportHeadsetIcon size={18} />
              <span>{isAr ? 'تواصل مع الدعم' : 'Contact Support'}</span>
            </a>
          </div>
        </div>
      )}
    </>
  );
}
