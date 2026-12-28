import { useState, useEffect } from 'react';
import { fetchPublicSettings } from '../api/client';
import TypewriterTitle from './TypewriterTitle';
import SupportButton from './SupportButton';
import Snowfall from './Snowfall';
import SantaGreeting from './SantaGreeting';

export default function Layout({ children, libraryName, onBackToLibraries, lang = 'en', onToggleLang, hero, showSupport = true }) {
  const isAr = lang === 'ar';
  const [siteSettings, setSiteSettings] = useState({
    support_url: '',
    winter_theme_enabled: false,
    greeting_text: '',
  });

  useEffect(() => {
    let cancelled = false;
    fetchPublicSettings()
      .then((data) => {
        if (cancelled || !data) return;
        setSiteSettings({
          support_url: data.support_url || '',
          winter_theme_enabled: Boolean(data.winter_theme_enabled),
          greeting_text: typeof data.greeting_text === 'string' ? data.greeting_text : '',
        });
      })
      .catch(() => {
        // Defaults keep support button hidden and winter theme disabled
      });

    const handleSettingsUpdated = (e) => {
      const detail = e?.detail || {};
      setSiteSettings((prev) => ({
        support_url: detail.support_url !== undefined ? (detail.support_url || '') : prev.support_url,
        winter_theme_enabled:
          detail.winter_theme_enabled !== undefined
            ? Boolean(detail.winter_theme_enabled)
            : prev.winter_theme_enabled,
        greeting_text:
          detail.greeting_text !== undefined ? (detail.greeting_text || '') : prev.greeting_text,
      }));
    };
    window.addEventListener('site-settings-updated', handleSettingsUpdated);

    return () => {
      cancelled = true;
      window.removeEventListener('site-settings-updated', handleSettingsUpdated);
    };
  }, []);

  const showWinterTheme = showSupport && siteSettings.winter_theme_enabled;

  return (
    <div className={`app-layout ${isAr ? 'rtl' : 'ltr'}`}>
      {showWinterTheme && <Snowfall />}
      <header className="app-header">
        <div className="header-inner">
          <button
            className="logo"
            id="app-logo"
            onClick={onBackToLibraries}
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0 }}
            aria-label="Telegram Movie Library"
          >
            <span className="logo-icon">🎬</span>
            <TypewriterTitle lang={lang} winterThemeEnabled={showWinterTheme} />
          </button>

          <div className="header-actions" style={{ display: 'flex', gap: '0.75rem', marginLeft: isAr ? '0' : 'auto', marginRight: isAr ? 'auto' : '0' }}>
            <button className="header-lang-btn" onClick={onToggleLang} style={{ background: 'rgba(255,255,255,0.06)', border: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', padding: '0.5rem 1rem', borderRadius: 'var(--radius-sm)', cursor: 'pointer', transition: 'all var(--transition-fast)' }}>
              🌐 {isAr ? 'English' : 'العربية'}
            </button>
          </div>
        </div>
      </header>
      {hero}
      <main className="main-content">
        {children}
      </main>
      <footer className="app-footer">
        <div className="footer-inner" dir="ltr">
          <span className="footer-brand">SocFix</span>
          <span className="footer-separator">—</span>
          <span className="footer-sub">Telegram Movie Library</span>
        </div>
      </footer>
      {showSupport && <SupportButton lang={lang} supportUrl={siteSettings.support_url} />}
      {showWinterTheme && (
        <SantaGreeting message={siteSettings.greeting_text} lang={lang} />
      )}
    </div>
  );
}


