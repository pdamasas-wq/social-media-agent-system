import { useState } from 'react';
import { CAMPAIGN_PLATFORMS } from '../lib/campaign';

const COLS = [
  { key: 'followers', label: 'Followers' },
  { key: 'new_followers', label: 'New followers' },
  { key: 'posts', label: 'Posts' },
  { key: 'reach', label: 'Reach' },
  { key: 'engagements', label: 'Engagements' },
  { key: 'link_clicks', label: 'Link clicks' },
];
const empty = (platform) => ({ platform, ...Object.fromEntries(COLS.map((c) => [c.key, ''])) });

export default function ReviewForm({ onSubmit, disabled }) {
  const [rows, setRows] = useState(['instagram', 'facebook', 'tiktok', 'linkedin'].map(empty));
  const [meta, setMeta] = useState({ goal: 'Grow organic reach and website traffic', language: 'Lithuanian', notes: '' });
  const unused = Object.keys(CAMPAIGN_PLATFORMS).filter((k) => !rows.some((r) => r.platform === k));

  const set = (i, key, value) => setRows(rows.map((r, j) => (j === i ? { ...r, [key]: value } : r)));
  const submit = (e) => {
    e.preventDefault();
    const metrics = rows.map((r) => ({
      platform: CAMPAIGN_PLATFORMS[r.platform]?.name || r.platform,
      ...Object.fromEntries(COLS.map((c) => [c.key, Math.max(0, parseInt(r[c.key], 10) || 0)])),
    }));
    onSubmit({ ...meta, metrics });
  };

  return (
    <form onSubmit={submit} className="card form">
      <p className="hint">Enter last week's numbers from each network's insights (Meta Business Suite, TikTok Studio, LinkedIn Analytics, YouTube Studio…). Engagements = likes + comments + shares + saves.</p>
      <div className="table-wrap">
        <table className="metrics">
          <thead>
            <tr><th>Network</th>{COLS.map((c) => <th key={c.key}>{c.label}</th>)}<th /></tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.platform}>
                <td>{CAMPAIGN_PLATFORMS[r.platform].name}</td>
                {COLS.map((c) => (
                  <td key={c.key}>
                    <input type="number" min={0} inputMode="numeric" aria-label={`${CAMPAIGN_PLATFORMS[r.platform].name} ${c.label}`} value={r[c.key]} onChange={(e) => set(i, c.key, e.target.value)} />
                  </td>
                ))}
                <td><button type="button" className="copy" aria-label="Remove" onClick={() => setRows(rows.filter((_, j) => j !== i))}>×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {unused.length > 0 && (
        <div className="tabs wrap">
          {unused.map((k) => (
            <button key={k} type="button" className="tab" onClick={() => setRows([...rows, empty(k)])}>+ {CAMPAIGN_PLATFORMS[k].name}</button>
          ))}
        </div>
      )}
      <div className="row">
        <label>Campaign goal
          <input type="text" value={meta.goal} onChange={(e) => setMeta({ ...meta, goal: e.target.value })} required />
        </label>
        <label>Report language
          <input type="text" value={meta.language} onChange={(e) => setMeta({ ...meta, language: e.target.value })} required />
        </label>
      </div>
      <label><span>Notes <span className="muted">(optional: what you posted, what changed)</span></span>
        <textarea rows={2} value={meta.notes} onChange={(e) => setMeta({ ...meta, notes: e.target.value })} />
      </label>
      <button type="submit" className="primary" disabled={disabled || rows.length === 0}>
        {disabled ? 'Reviewing…' : 'Review performance'}
      </button>
    </form>
  );
}
