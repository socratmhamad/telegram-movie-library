import { useState, useEffect } from 'react';

const DISMISSED_STORAGE_KEY = 'socfix_dismissed_greeting';

function readDismissedText() {
  try {
    return window.sessionStorage.getItem(DISMISSED_STORAGE_KEY);
  } catch {
    return null;
  }
}

function saveDismissedText(text) {
  try {
    window.sessionStorage.setItem(DISMISSED_STORAGE_KEY, text);
  } catch {
    // Ignore storage quota or privacy-mode failures
  }
}

function SantaCharacterIcon() {
  return (
    <svg
      className="santa-character-svg"
      viewBox="0 0 88 96"
      fill="none"
      aria-hidden="true"
    >
      {/* Waving left arm (on viewer's left) */}
      <g className="santa-wave-arm">
        <path
          d="M23 58C16 55 11 49 10 42"
          stroke="#dc2626"
          strokeWidth="11"
          strokeLinecap="round"
        />
        <circle cx="10.5" cy="40.5" r="5.5" fill="#f9fafb" />
        <circle cx="10" cy="37" r="4.8" fill="#dc2626" />
        <circle cx="10" cy="36.2" r="3.8" fill="#f9fafb" opacity="0.22" />
      </g>

      {/* Right arm resting warmly */}
      <path
        d="M65 58C71 62 74 68 73 74"
        stroke="#dc2626"
        strokeWidth="10"
        strokeLinecap="round"
      />
      <circle cx="73" cy="75" r="5" fill="#f9fafb" />

      {/* Coat / torso */}
      <path
        d="M22 60C22 53 31 50 44 50C57 50 66 53 66 60L70 86C70 89 67.5 91 64.5 91H23.5C20.5 91 18 89 18 86L22 60Z"
        fill="#dc2626"
      />
      {/* Coat shading */}
      <path
        d="M44 50C57 50 66 53 66 60L70 86C70 89 67.5 91 64.5 91H44V50Z"
        fill="#b91c1c"
        opacity="0.35"
      />
      {/* White fur center trim */}
      <rect x="40.5" y="54" width="7" height="36" rx="3.5" fill="#f9fafb" />
      {/* White fur bottom hem */}
      <rect x="17" y="83" width="54" height="9" rx="4.5" fill="#f9fafb" />
      {/* Belt */}
      <rect x="20" y="69" width="48" height="7" rx="3.5" fill="#1f2937" />
      {/* Gold buckle matching SocFix palette */}
      <rect
        x="38"
        y="67.5"
        width="12"
        height="10"
        rx="2.2"
        fill="#1f2937"
        stroke="#f59e0b"
        strokeWidth="2.5"
      />

      {/* Head */}
      <circle cx="44" cy="36" r="16" fill="#fde2c4" />
      {/* Rosy cheeks */}
      <ellipse cx="35.5" cy="39.5" rx="3.2" ry="2.1" fill="#fca5a5" opacity="0.6" />
      <ellipse cx="52.5" cy="39.5" rx="3.2" ry="2.1" fill="#fca5a5" opacity="0.6" />
      {/* Eyes */}
      <circle cx="38.5" cy="34.5" r="2" fill="#111827" />
      <circle cx="49.5" cy="34.5" r="2" fill="#111827" />
      <circle cx="39.2" cy="33.8" r="0.65" fill="#ffffff" />
      <circle cx="50.2" cy="33.8" r="0.65" fill="#ffffff" />

      {/* Fluffy beard */}
      <path
        d="M27 38C26.5 47.5 32 58 44 59.5C56 58 61.5 47.5 61 38C57 42.5 52 44.5 44 44.5C36 44.5 31 42.5 27 38Z"
        fill="#f9fafb"
      />
      <path
        d="M44 44.5C52 44.5 57 42.5 61 38C61.5 47.5 56 58 44 59.5V44.5Z"
        fill="#e5e7eb"
        opacity="0.45"
      />
      {/* Mustache */}
      <path
        d="M44 41.2C41 38.8 35.5 39.2 33 43.2C36.8 44 41.2 43.8 44 41.8C46.8 43.8 51.2 44 55 43.2C52.5 39.2 47 38.8 44 41.2Z"
        fill="#ffffff"
      />
      {/* Nose */}
      <circle cx="44" cy="38.5" r="3" fill="#f87171" />
      <circle cx="43.1" cy="37.6" r="0.9" fill="#fecaca" />

      {/* Santa Hat */}
      <path
        d="M26 26C28 11 40 4 54 7C62 9 67 16 68 25C62 20 56 18 50 18.5C40 19 32 22 26 26Z"
        fill="#dc2626"
      />
      <path
        d="M50 18.5C56 18 62 20 68 25C66.8 18 62.5 11.5 55.5 8.5C54.5 13 52.5 16 50 18.5Z"
        fill="#b91c1c"
        opacity="0.55"
      />
      {/* Hat brim */}
      <rect x="24" y="21.5" width="40" height="8.5" rx="4.25" fill="#f9fafb" />
      <rect x="24" y="26" width="40" height="4" rx="2" fill="#e5e7eb" opacity="0.5" />
      {/* Pom-pom */}
      <circle cx="69" cy="26" r="5" fill="#f9fafb" />
    </svg>
  );
}

export default function SantaGreeting({ message = '', lang = 'ar' }) {
  const isAr = lang === 'ar';
  const trimmedMessage = (message || '').trim();
  const hasMessage = trimmedMessage.length > 0;

  const [isReady, setIsReady] = useState(false);
  const [isBubbleOpen, setIsBubbleOpen] = useState(false);

  // Gentle entrance delay so greeting doesn't compete with splash screen or title animation
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setIsReady(true);
    }, 1200);
    return () => window.clearTimeout(timer);
  }, []);

  // Re-open automatically when a new non-empty message differs from what was dismissed this session
  useEffect(() => {
    if (!hasMessage) {
      setIsBubbleOpen(false);
      return;
    }
    const dismissed = readDismissedText();
    setIsBubbleOpen(dismissed !== trimmedMessage);
  }, [trimmedMessage, hasMessage]);

  if (!isReady) return null;

  const handleDismiss = () => {
    if (hasMessage) {
      saveDismissedText(trimmedMessage);
    }
    setIsBubbleOpen(false);
  };

  const handleCharacterClick = () => {
    if (!hasMessage) return;
    setIsBubbleOpen((prev) => !prev);
  };

  return (
    <div className="santa-greeting" id="santa-greeting" aria-live="polite">
      {hasMessage && isBubbleOpen && (
        <div
          className="santa-bubble"
          role="status"
          dir={isAr ? 'rtl' : 'ltr'}
        >
          <button
            type="button"
            className="santa-bubble-close"
            onClick={handleDismiss}
            aria-label={isAr ? 'إغلاق الرسالة' : 'Dismiss greeting'}
          >
            ✕
          </button>
          <p className="santa-bubble-text">{trimmedMessage}</p>
        </div>
      )}

      <button
        type="button"
        className={`santa-character-btn ${hasMessage ? 'is-interactive' : ''}`}
        onClick={handleCharacterClick}
        aria-label={
          hasMessage
            ? (isAr ? 'عرض أو إخفاء رسالة الترحيب' : 'Toggle greeting message')
            : (isAr ? 'شخصية بابا نويل' : 'Santa greeting character')
        }
        aria-expanded={hasMessage ? isBubbleOpen : undefined}
        disabled={!hasMessage}
      >
        <SantaCharacterIcon />
      </button>
    </div>
  );
}
