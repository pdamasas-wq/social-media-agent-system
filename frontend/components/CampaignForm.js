import { useEffect, useState } from 'react';
import { CAMPAIGN_PLATFORMS } from '../lib/campaign';

const TEXT = [
  { name: 'business', label: 'Brand / business', placeholder: 'e.g. Duonos namai, a family bakery in Vilnius' },
  { name: 'offer', label: 'What you want more traffic for', placeholder: 'e.g. Online sourdough orders with home delivery' },
  { name: 'targetAudience', label: 'Target audience', placeholder: 'e.g. Young families in Vilnius' },
  { name: 'brandVoice', label: 'Brand voice', placeholder: 'e.g. Warm, local, a bit playful' },
];

export default function CampaignForm({ onSubmit, disabled, prefill }) {
  const [form, setForm] = useState({
    business: '', offer: '', targetAudience: '', brandVoice: '', website: '',
    goal: 'Grow organic reach and website traffic', language: 'Lithuanian', weeks: 4, postsPerWeek: 3,
    platforms: ['instagram', 'facebook', 'tiktok', 'linkedin'], competitorInsights: '',
  });
  // Filled from the Competitors tab ("Use in campaign").
  useEffect(() => {
    if (prefill) setForm((f) => ({ ...f, ...Object.fromEntries(Object.entries(prefill).filter(([, v]) => v)) }));
  }, [prefill]);
  const change = (e) => setForm({ ...form, [e.target.name]: e.target.value });
  const toggle = (k) => setForm({
    ...form,
    platforms: form.platforms.includes(k) ? form.platforms.filter((p) => p !== k) : [...form.platforms, k],
  });
  const submit = (e) => {
    e.preventDefault();
    onSubmit({ ...form, weeks: Number(form.weeks), postsPerWeek: Number(form.postsPerWeek), website: form.website.trim() });
  };

  return (
    <form onSubmit={submit} className="card form">
      <div className="row">
        {TEXT.map((f) => (
          <label key={f.name}>{f.label}
            <input type="text" name={f.name} value={form[f.name]} onChange={change} required placeholder={f.placeholder} />
          </label>
        ))}
      </div>
      <div className="row">
        <label><span>Website <span className="muted">(for tracked UTM links)</span></span>
          <input type="text" name="website" value={form.website} onChange={change} placeholder="https://example.com/landing" />
        </label>
        <label>Campaign goal
          <input type="text" name="goal" value={form.goal} onChange={change} required />
        </label>
      </div>

      <fieldset className="platform-picker">
        <legend>Networks</legend>
        {Object.entries(CAMPAIGN_PLATFORMS).map(([k, p]) => (
          <label key={k} className="check chip">
            <input type="checkbox" checked={form.platforms.includes(k)} onChange={() => toggle(k)} />
            <span>{p.name}</span>
          </label>
        ))}
      </fieldset>

      <div className="row small">
        <label>Weeks
          <input type="number" name="weeks" min={1} max={12} value={form.weeks} onChange={change} required />
        </label>
        <label>Posts per week, per network
          <input type="number" name="postsPerWeek" min={1} max={14} value={form.postsPerWeek} onChange={change} required />
        </label>
        <label>Content language
          <input type="text" name="language" value={form.language} onChange={change} required />
        </label>
      </div>

      <label><span>Competitor practices to adapt <span className="muted">(optional: run the Competitors tab and press “Use in campaign”)</span></span>
        <textarea name="competitorInsights" rows={form.competitorInsights ? 6 : 2} value={form.competitorInsights} onChange={change}
          placeholder="e.g. Rival X gets 50k views with daily behind-the-scenes Reels; we adapt it as our baker's 5am routine" />
      </label>

      <button type="submit" className="primary" disabled={disabled || form.platforms.length === 0}>
        {disabled ? 'Planning…' : 'Build campaign'}
      </button>
    </form>
  );
}
