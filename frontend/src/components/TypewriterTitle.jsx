import { useState, useEffect } from 'react';

function SantaHatIcon() {
  return (
    <svg
      className="santa-hat-icon"
      viewBox="0 0 40 32"
      fill="none"
      aria-hidden="true"
    >
      {/* Main red hat cone drooping gently */}
      <path
        d="M5 24C7.5 11 16 4 27 6.5C31.5 7.5 34.5 12 35.5 18.5C31 15 26 14 23 15C21 15.6 19.5 19.5 22 24H5Z"
        fill="#dc2626"
      />
      {/* Subtle shading fold */}
      <path
        d="M23 15C26 14 31 15 35.5 18.5C34.2 14.2 31.8 10.6 28.4 8.5C27.2 10.8 25.4 13.1 23 15Z"
        fill="#b91c1c"
        opacity="0.7"
      />
      {/* Highlight */}
      <path
        d="M11 20C12.8 12.8 18 8.3 25 8.1"
        stroke="#fca5a5"
        strokeWidth="1.6"
        strokeLinecap="round"
        opacity="0.45"
      />
      {/* White fluffy brim */}
      <rect x="2.5" y="21.5" width="23.5" height="6.8" rx="3.4" fill="#f9fafb" />
      <rect x="2.5" y="24.8" width="23.5" height="3.5" rx="1.75" fill="#e5e7eb" opacity="0.65" />
      {/* Fluffy pom-pom */}
      <circle cx="35.2" cy="19.8" r="4" fill="#f9fafb" />
      <circle cx="36" cy="21" r="2.2" fill="#e5e7eb" opacity="0.6" />
    </svg>
  );
}

export default function TypewriterTitle({ lang = 'en', winterThemeEnabled = false }) {
  const isAr = lang === 'ar';
  const targetText = isAr ? 'مكتبة أفلام التليغرام' : 'Telegram Movie Library';

  const [text, setText] = useState('');
  const [isDeleting, setIsDeleting] = useState(false);

  useEffect(() => {
    // Reset immediately when language changes
    setText('');
    setIsDeleting(false);
  }, [targetText]);

  useEffect(() => {
    let timer;

    if (!isDeleting) {
      // Typing phase: ~80ms per character
      if (text.length < targetText.length) {
        timer = setTimeout(() => {
          setText(targetText.slice(0, text.length + 1));
        }, 80);
      } else {
        // Full text reached: pause 2.5s (2500ms) for reading
        timer = setTimeout(() => {
          setIsDeleting(true);
        }, 2500);
      }
    } else {
      // Deleting phase: ~40ms per character
      if (text.length > 0) {
        timer = setTimeout(() => {
          setText(targetText.slice(0, text.length - 1));
        }, 40);
      } else {
        // Empty text reached: pause 0.5s (500ms) before retyping
        timer = setTimeout(() => {
          setIsDeleting(false);
        }, 500);
      }
    }

    return () => clearTimeout(timer);
  }, [text, isDeleting, targetText]);

  return (
    <span className={`header-typewriter-title ${isAr ? 'ar' : 'en'}`} aria-label={targetText}>
      {winterThemeEnabled && <SantaHatIcon />}
      <span className="typewriter-text">{text}</span>
      <span className="typewriter-cursor" aria-hidden="true">|</span>
    </span>
  );
}
