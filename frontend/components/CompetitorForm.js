import { useState } from 'react';
import { BROWSER_MODE } from '../lib/mode';
import { CAMPAIGN_PLATFORMS } from '../lib/campaign';

const US = [
  { name: 'business', label: 'Our brand / business', placeholder: 'e.g. Duonos namai, a family bakery in Vilnius' },
  { name: 'offer', label: 'What we offer', placeholder: 'e.g. Online sourdough orders with delivery' },
  { name: 'targetAudience', label: 'Our audience', placeholder: 'e.g. Young families in Vilnius' },
];
const emptyCompetitor = () => ({ name: '', website: '', handles: '', notes: '' });

export default function CompetitorForm({ onSubmit, disabled }) {
  const [form, setForm] = useState({
    business: '', offer: '', targetAudience: '', language: 'Lithuanian',
    platforms: ['instagram', 'facebook', 'tiktok', 'linkedin'],
  });
  const [competitors, setCompetitors] = useState([emptyCompetitor(), emptyCompetitor()]);
  const change = (e) => setForm({ ...form, [e.target.name]: e.target.value });
  const toggle = (k) => setForm({ ...form, platforms: form.platforms.includes(k) ? form.platforms.filter((p) => p !== k) : [...form.platforms, k] });
  const setC = (i, key, value) => setCompetitors(competitors.map((c, j) => (j === i ? { ...c, [key]: value } : c)));
  const submit = (e) => {
    e.preventDefault();
    onSubmit({ ...form, competitors: competitors.filter((c) => c.name.trim()).map((c) => ({ ...c, name: c.name.trim() })) });
  };

  return (
    <form onSubmit={submit} className="card form">
      <div className="row">
        {US.map((f) => (
          <label key={f.name}>{f.label}
            <input type="text" name={f.name} value={form[f.name]} onChange={change} required placeholder={f.placeholder} />
          </label>
        ))}
      </div>
      <fieldset className="platform-picker">
        <legend>Our networks</legend>
        {Object.entries(CAMPAIGN_PLATFORMS).map(([k, p]) => (
          <label key={k} className="check chip">
            <input type="checkbox" checked={form.platforms.includes(k)} onChange={() => toggle(k)} />
            <span>{p.name}</span>
          </label>
        ))}
      </fieldset>

      <p className="hint">
        The agents can't log in to social networks, so they learn from what you give them: open each competitor's profiles,
        sort by most popular, and paste their best posts (text, what the video shows, views/likes) and what you notice.
        {!BROWSER_MODE && ' Their website is read automatically for positioning.'}
      </p>

      {competitors.map((c, i) => (
        <div key={i} className="competitor">
          <div className="platform-head">
            <h3>Competitor {i + 1}</h3>
            {competitors.length > 1 && (
              <button type="button" className="copy" onClick={() => setCompetitors(competitors.filter((_, j) => j !== i))}>Remove</button>
            )}
          </div>
          <div className="row">
            <label>Name
              <input type="text" value={c.name} onChange={(e) => setC(i, 'name', e.target.value)} required={i === 0} placeholder="e.g. Kepykla X" />
            </label>
            <label>Website
              <input type="text" value={c.website} onChange={(e) => setC(i, 'website', e.target.value)} placeholder="https://..." />
            </label>
            <label>Profiles
              <input type="text" value={c.handles} onChange={(e) => setC(i, 'handles', e.target.value)} placeholder="IG @kepyklax, TikTok @kepyklax" />
            </label>
          </div>
          <label><span>What works for them <span className="muted">(paste best posts, numbers, observations)</span></span>
            <textarea rows={4} maxLength={4000} value={c.notes} onChange={(e) => setC(i, 'notes', e.target.value)}
              placeholder={'e.g. Reel "5am at the bakery" - 48k views, 900 likes\nPost 4-5x/week, always reply to comments, monthly giveaway with a coffee shop'} />
          </label>
        </div>
      ))}
      {competitors.length < 5 && (
        <button type="button" className="tab" style={{ alignSelf: 'flex-start' }} onClick={() => setCompetitors([...competitors, emptyCompetitor()])}>+ Add competitor</button>
      )}

      <label style={{ maxWidth: 260 }}>Report language
        <input type="text" name="language" value={form.language} onChange={change} required />
      </label>
      <button type="submit" className="primary" disabled={disabled}>
        {disabled ? 'Analyzing…' : 'Analyze competitors'}
      </button>
    </form>
  );
}
