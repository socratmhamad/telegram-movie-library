import { useEffect, useRef } from 'react';
import { trackVisit } from '../api/client';

const VISITOR_ID_KEY = 'socfix_visitor_id';
const LEGACY_VISITOR_ID_KEY = '_vid';

function generateVisitorId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'v-' + Math.random().toString(36).slice(2) + '-' + Date.now().toString(36);
}

function getOrCreateVisitorId() {
  try {
    let visitorId = localStorage.getItem(VISITOR_ID_KEY);
    if (!visitorId) {
      // Preserve existing legacy visitor ID so returning users remain counted as the same visitor
      visitorId = localStorage.getItem(LEGACY_VISITOR_ID_KEY) || generateVisitorId();
      localStorage.setItem(VISITOR_ID_KEY, visitorId);
    }
    return visitorId;
  } catch {
    // Private mode or restricted webviews may block localStorage
    return generateVisitorId();
  }
}

/**
 * Lightweight visitor tracking hook.
 * Generates a persistent visitor_id in localStorage (`socfix_visitor_id`) and sends
 * a beacon on each page path change (survives VPN / IP changes).
 */
export default function useTracking() {
  const lastPath = useRef('');

  useEffect(() => {
    const visitorId = getOrCreateVisitorId();

    const sendBeacon = () => {
      const path = window.location.pathname + window.location.hash;
      if (path === lastPath.current) return;
      lastPath.current = path;

      trackVisit({
        visitor_id: visitorId,
        page: path,
        referrer: document.referrer || '',
        screen_width: window.screen?.width || window.innerWidth,
      });
    };

    // Track initial page load
    sendBeacon();

    // Track hash/popstate changes (SPA navigation)
    window.addEventListener('hashchange', sendBeacon);
    window.addEventListener('popstate', sendBeacon);

    // Also track pushState calls (React Router uses these)
    const origPush = history.pushState;
    history.pushState = function (...args) {
      origPush.apply(this, args);
      setTimeout(sendBeacon, 0);
    };

    return () => {
      window.removeEventListener('hashchange', sendBeacon);
      window.removeEventListener('popstate', sendBeacon);
      history.pushState = origPush;
    };
  }, []);
}
