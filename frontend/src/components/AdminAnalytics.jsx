import { useState, useEffect, useCallback } from 'react';
import {
  adminFetchAnalyticsSummary,
  adminFetchAnalyticsVisitors,
  adminFetchAnalyticsBreakdown,
  adminFetchAnalyticsCharts,
} from '../api/client';

// ---------------------------------------------------------------------------
// Mini bar chart (pure CSS/HTML)
// ---------------------------------------------------------------------------
function BarChart({ data, title, color = '#E5A00D' }) {
  if (!data || data.length === 0) return null;
  const max = Math.max(...data.map((d) => d.count), 1);

  return (
    <div className="analytics-chart-card">
      <h3 className="analytics-chart-title">{title}</h3>
      <div className="analytics-bar-chart">
        {data.map((d, i) => (
          <div key={i} className="analytics-bar-col" title={`${d.label}: ${d.count}`}>
            <div
              className="analytics-bar"
              style={{
                height: `${(d.count / max) * 100}%`,
                background: color,
              }}
            />
            <span className="analytics-bar-label">
              {d.label?.length > 5 ? d.label.slice(5) : d.label}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Device distribution donut card (Mobile / Tablet / Desktop)
// ---------------------------------------------------------------------------
const DEVICE_META = {
  mobile: { color: '#F59E0B', icon: '📱', ar: 'موبايل', en: 'Mobile' },
  tablet: { color: '#B45309', icon: '📲', ar: 'تابلت', en: 'Tablet' },
  desktop: { color: '#FDE68A', icon: '💻', ar: 'كمبيوتر', en: 'Desktop' },
  other: { color: '#6B7280', icon: '🌐', ar: 'أخرى', en: 'Other' },
};

function DeviceDistributionCard({ data, isAr }) {
  const counts = { mobile: 0, tablet: 0, desktop: 0, other: 0 };
  (data || []).forEach((item) => {
    const key = (item.label || '').trim().toLowerCase();
    const count = Number(item.count) || 0;
    if (key === 'mobile') counts.mobile += count;
    else if (key === 'tablet') counts.tablet += count;
    else if (key === 'desktop') counts.desktop += count;
    else counts.other += count;
  });

  const orderedKeys = ['mobile', 'desktop', 'tablet'];
  if (counts.other > 0) orderedKeys.push('other');

  const total = orderedKeys.reduce((sum, key) => sum + counts[key], 0);
  const radius = 52;
  const circumference = 2 * Math.PI * radius;

  let offset = 0;
  const segments = total > 0
    ? orderedKeys
        .filter((key) => counts[key] > 0)
        .map((key) => {
          const ratio = counts[key] / total;
          const length = ratio * circumference;
          const seg = { key, length, offset, color: DEVICE_META[key].color };
          offset += length;
          return seg;
        })
    : [];

  return (
    <div className="analytics-breakdown-card analytics-device-card">
      <h3 className="analytics-breakdown-title">
        📱 {isAr ? 'توزيع الزوار حسب الجهاز' : 'Visitors by Device Type'}
      </h3>

      {total === 0 ? (
        <div className="analytics-empty-hint">
          {isAr ? 'لا توجد بيانات أجهزة كافية بعد' : 'No device data yet'}
        </div>
      ) : (
        <div className="analytics-device-layout">
          <div className="analytics-donut-wrap">
            <svg className="analytics-donut-svg" viewBox="0 0 132 132" aria-label={isAr ? 'توزيع الأجهزة' : 'Device distribution'}>
              <circle
                cx="66"
                cy="66"
                r={radius}
                fill="none"
                stroke="rgba(255, 255, 255, 0.06)"
                strokeWidth="14"
              />
              {segments.map((seg) => (
                <circle
                  key={seg.key}
                  cx="66"
                  cy="66"
                  r={radius}
                  fill="none"
                  stroke={seg.color}
                  strokeWidth="14"
                  strokeDasharray={`${seg.length} ${circumference}`}
                  strokeDashoffset={-seg.offset}
                  transform="rotate(-90 66 66)"
                  className="analytics-donut-segment"
                />
              ))}
            </svg>
            <div className="analytics-donut-center">
              <span className="analytics-donut-total">{total}</span>
              <span className="analytics-donut-caption">{isAr ? 'زيارة' : 'visits'}</span>
            </div>
          </div>

          <div className="analytics-device-legend">
            {orderedKeys.map((key) => {
              const meta = DEVICE_META[key];
              const count = counts[key];
              const pct = total > 0 ? ((count / total) * 100).toFixed(1) : '0.0';
              return (
                <div key={key} className="analytics-device-item">
                  <span className="analytics-device-dot" style={{ background: meta.color }} />
                  <span className="analytics-device-name">
                    <span aria-hidden="true">{meta.icon}</span>{' '}
                    {isAr ? meta.ar : meta.en}
                  </span>
                  <span className="analytics-device-count">{count}</span>
                  <span className="analytics-device-pct">{pct}%</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Breakdown table
// ---------------------------------------------------------------------------
function BreakdownTable({ data, title, icon, highlightTelegram = false }) {
  if (!data || data.length === 0) return null;
  const total = data.reduce((s, d) => s + d.count, 0);

  return (
    <div className="analytics-breakdown-card">
      <h3 className="analytics-breakdown-title">{icon} {title}</h3>
      <div className="analytics-breakdown-list">
        {data.map((item, i) => {
          const pct = total > 0 ? ((item.count / total) * 100).toFixed(1) : 0;
          const isTelegram = highlightTelegram && (item.label || '').toLowerCase() === 'telegram';
          return (
            <div key={i} className="analytics-breakdown-row">
              <span className={`analytics-breakdown-label ${isTelegram ? 'is-telegram' : ''}`}>
                {isTelegram ? '✈️ ' : ''}
                {item.label || (title ? 'Unknown' : '-')}
              </span>
              <div className="analytics-breakdown-bar-wrap">
                <div
                  className={`analytics-breakdown-bar-fill ${isTelegram ? 'is-telegram' : ''}`}
                  style={{ width: `${pct}%` }}
                />
              </div>
              <span className="analytics-breakdown-count">{item.count}</span>
              <span className="analytics-breakdown-pct">{pct}%</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main analytics component
// ---------------------------------------------------------------------------
export default function AdminAnalytics({ lang = 'en' }) {
  const isAr = lang === 'ar';
  const [summary, setSummary] = useState(null);
  const [visitors, setVisitors] = useState(null);
  const [breakdown, setBreakdown] = useState(null);
  const [charts, setCharts] = useState(null);
  const [loading, setLoading] = useState(true);
  const [visitorPage, setVisitorPage] = useState(1);
  const [subTab, setSubTab] = useState('overview');

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [sumRes, brkRes, chtRes] = await Promise.all([
        adminFetchAnalyticsSummary(),
        adminFetchAnalyticsBreakdown(),
        adminFetchAnalyticsCharts(),
      ]);
      setSummary(sumRes);
      setBreakdown(brkRes);
      setCharts(chtRes);
    } catch (err) {
      console.error('Analytics load error:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadVisitors = useCallback(async (pg = 1) => {
    try {
      const res = await adminFetchAnalyticsVisitors({ page: pg, pageSize: 30 });
      setVisitors(res);
      setVisitorPage(pg);
    } catch (err) {
      console.error('Visitors load error:', err);
    }
  }, []);

  useEffect(() => {
    loadData();
    loadVisitors(1);
  }, [loadData, loadVisitors]);

  if (loading && !summary) {
    return (
      <div className="loading-spinner" style={{ padding: '3rem' }}>
        <div className="spinner" />
      </div>
    );
  }

  return (
    <div className="analytics-container">
      {/* Sub-tabs */}
      <div className="analytics-subtabs">
        <button
          className={`analytics-subtab ${subTab === 'overview' ? 'active' : ''}`}
          onClick={() => setSubTab('overview')}
        >
          {isAr ? '📊 نظرة عامة' : '📊 Overview'}
        </button>
        <button
          className={`analytics-subtab ${subTab === 'visitors' ? 'active' : ''}`}
          onClick={() => { setSubTab('visitors'); loadVisitors(1); }}
        >
          {isAr ? '👥 الزوار' : '👥 Visitors'}
        </button>
        <button
          className={`analytics-subtab ${subTab === 'breakdown' ? 'active' : ''}`}
          onClick={() => setSubTab('breakdown')}
        >
          {isAr ? '📈 تفاصيل' : '📈 Breakdown'}
        </button>
      </div>

      {/* ---- OVERVIEW TAB ---- */}
      {subTab === 'overview' && summary && (
        <>
          {/* Summary cards */}
          <div className="analytics-summary-grid">
            <div className="analytics-stat-card">
              <div className="analytics-stat-value">{summary.total_visits}</div>
              <div className="analytics-stat-label">{isAr ? 'إجمالي الزيارات' : 'Total Visits'}</div>
            </div>
            <div
              className="analytics-stat-card"
              title={
                isAr
                  ? 'يُحتسب عبر معرّف الزائر الثابت (مقاوم لتغيير VPN/IP) مع الرجوع للـ IP للزيارات القديمة'
                  : 'Counted via persistent visitor_id (resilient to VPN/IP changes), falling back to IP for legacy rows'
              }
            >
              <div className="analytics-stat-value">{summary.unique_visitors}</div>
              <div className="analytics-stat-label">{isAr ? 'زوار فريدون' : 'Unique Visitors'}</div>
              <div className="analytics-stat-hint">
                {isAr ? 'معرّف ثابت (مقاوم للـ VPN)' : 'Persistent ID (VPN-proof)'}
              </div>
            </div>
            <div className="analytics-stat-card accent">
              <div className="analytics-stat-value">{summary.active_today}</div>
              <div className="analytics-stat-label">{isAr ? 'نشطون اليوم' : 'Active Today'}</div>
            </div>
            <div className="analytics-stat-card">
              <div className="analytics-stat-value">{summary.active_this_week}</div>
              <div className="analytics-stat-label">{isAr ? 'هذا الأسبوع' : 'This Week'}</div>
            </div>
            <div className="analytics-stat-card">
              <div className="analytics-stat-value">{summary.active_this_month}</div>
              <div className="analytics-stat-label">{isAr ? 'هذا الشهر' : 'This Month'}</div>
            </div>
          </div>

          {/* Charts */}
          {charts && (
            <div className="analytics-charts-row">
              <BarChart
                data={charts.daily}
                title={isAr ? 'الزيارات اليومية (آخر 30 يوم)' : 'Daily Visits (Last 30 Days)'}
                color="#E5A00D"
              />
              <BarChart
                data={charts.monthly}
                title={isAr ? 'الزيارات الشهرية' : 'Monthly Visits'}
                color="#FCD34D"
              />
            </div>
          )}

          {/* Quick breakdowns */}
          {breakdown && (
            <>
              <div className="analytics-breakdown-grid">
                <DeviceDistributionCard data={breakdown.by_device} isAr={isAr} />
                <BreakdownTable data={breakdown.by_country} title={isAr ? 'حسب البلد' : 'By Country'} icon="🌍" />
              </div>
              <div className="analytics-breakdown-grid">
                <BreakdownTable data={breakdown.by_os} title={isAr ? 'أكثر الأنظمة استخداماً' : 'Top Operating Systems'} icon="💻" />
                <BreakdownTable
                  data={breakdown.by_browser}
                  title={isAr ? 'أكثر المتصفحات استخداماً' : 'Top Browsers'}
                  icon="🌐"
                  highlightTelegram
                />
              </div>
            </>
          )}
        </>
      )}

      {/* ---- VISITORS TAB ---- */}
      {subTab === 'visitors' && visitors && (
        <div className="analytics-visitors-section">
          <div className="analytics-visitors-header">
            <span>{isAr ? `${visitors.total} زيارة` : `${visitors.total} visits`}</span>
            <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>
              {isAr ? `صفحة ${visitors.page} / ${visitors.total_pages}` : `Page ${visitors.page} / ${visitors.total_pages}`}
            </span>
          </div>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>{isAr ? 'التاريخ' : 'Date'}</th>
                  <th>{isAr ? 'البلد' : 'Country'}</th>
                  <th>{isAr ? 'المدينة' : 'City'}</th>
                  <th>{isAr ? 'الجهاز' : 'Device'}</th>
                  <th>{isAr ? 'النظام' : 'OS'}</th>
                  <th>{isAr ? 'المتصفح' : 'Browser'}</th>
                  <th>IP</th>
                  <th>{isAr ? 'المصدر' : 'Referrer'}</th>
                  <th>{isAr ? 'الصفحة' : 'Page'}</th>
                </tr>
              </thead>
              <tbody>
                {visitors.items.map((v) => (
                  <tr key={v.id}>
                    <td style={{ whiteSpace: 'nowrap', fontSize: '0.8rem' }}>
                      {v.created_at ? new Date(v.created_at).toLocaleString() : '-'}
                    </td>
                    <td>{v.country || '-'}</td>
                    <td>{v.city || '-'}</td>
                    <td>{v.device_type || '-'}</td>
                    <td>{v.os || '-'}</td>
                    <td>
                      {(v.browser || '').toLowerCase() === 'telegram' ? (
                        <span className="analytics-telegram-pill">✈️ Telegram</span>
                      ) : (
                        v.browser || '-'
                      )}
                    </td>
                    <td style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{v.ip_address || '-'}</td>
                    <td>{v.referrer || '-'}</td>
                    <td style={{ maxWidth: '150px', overflow: 'hidden', textOverflow: 'ellipsis' }}>{v.page_path || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {visitors.total_pages > 1 && (
            <div className="analytics-pagination">
              <button
                className="admin-btn"
                disabled={visitorPage <= 1}
                onClick={() => loadVisitors(visitorPage - 1)}
              >
                {isAr ? 'السابق' : 'Prev'}
              </button>
              <span>{visitorPage} / {visitors.total_pages}</span>
              <button
                className="admin-btn"
                disabled={visitorPage >= visitors.total_pages}
                onClick={() => loadVisitors(visitorPage + 1)}
              >
                {isAr ? 'التالي' : 'Next'}
              </button>
            </div>
          )}
        </div>
      )}

      {/* ---- BREAKDOWN TAB ---- */}
      {subTab === 'breakdown' && breakdown && (
        <div className="analytics-breakdown-grid full">
          <BreakdownTable data={breakdown.by_country} title={isAr ? 'حسب البلد' : 'By Country'} icon="🌍" />
          <BreakdownTable data={breakdown.by_device} title={isAr ? 'حسب الجهاز' : 'By Device'} icon="📱" />
          <BreakdownTable data={breakdown.by_os} title={isAr ? 'حسب نظام التشغيل' : 'By OS'} icon="💻" />
          <BreakdownTable data={breakdown.by_browser} title={isAr ? 'حسب المتصفح' : 'By Browser'} icon="🌐" highlightTelegram />
          <BreakdownTable data={breakdown.top_pages} title={isAr ? 'أكثر الصفحات زيارة' : 'Top Pages'} icon="📄" />
          <BreakdownTable data={breakdown.by_referrer} title={isAr ? 'حسب المصدر' : 'By Referrer'} icon="🔗" />
        </div>
      )}
    </div>
  );
}
