import { CAMPAIGN_PLATFORMS } from '../lib/campaign';
import CopyButton from './CopyButton';

function download(results) {
  const parts = [
    '# Campaign strategy', results.strategy,
    ...Object.entries(results.calendars).flatMap(([k, v]) => [`# ${CAMPAIGN_PLATFORMS[k]?.name || k} calendar`, v]),
    '# Community playbook', results.community,
    '# Tracking links', ...Object.entries(results.tracking_links).map(([k, v]) => `- ${k}: ${v}`),
  ];
  const url = URL.createObjectURL(new Blob([parts.join('\n\n')], { type: 'text/markdown' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = `${results.meta?.utm_campaign || 'campaign'}.md`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function CampaignResults({ results }) {
  if (!results) return null;
  const links = Object.entries(results.tracking_links || {});
  return (
    <section className="results">
      {results.meta?.mock && <p className="notice">Mock mode: no model token is configured, so these are placeholder outputs.</p>}
      <div className="card">
        <div className="platform-head">
          <h2>Campaign strategy</h2>
          <button type="button" className="copy" onClick={() => download(results)}>Download all (.md)</button>
        </div>
        <pre>{results.strategy}</pre>
      </div>

      {links.length > 0 && (
        <div className="card">
          <h2>Tracked links</h2>
          <p className="hint">Use these instead of the plain URL so Google Analytics shows organic traffic per network (Acquisition → Traffic acquisition, filter by medium “organic_social”).</p>
          <ul className="links">
            {links.map(([k, v]) => (
              <li key={k}><strong>{CAMPAIGN_PLATFORMS[k]?.name || k}</strong> <code>{v}</code> <CopyButton text={v} /></li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid">
        {Object.entries(results.calendars).map(([k, text]) => (
          <div key={k} className={`card platform p-${k}`}>
            <div className="platform-head">
              <h3>{CAMPAIGN_PLATFORMS[k]?.name || k} calendar</h3>
              <CopyButton text={text} />
            </div>
            <pre>{text}</pre>
          </div>
        ))}
      </div>

      <div className="card">
        <div className="platform-head">
          <h2>Community manager playbook</h2>
          <CopyButton text={results.community} />
        </div>
        <pre>{results.community}</pre>
      </div>
    </section>
  );
}
