import { useEffect, useState } from 'react';
import { BROWSER_MODE } from '../lib/mode';
import { PROVIDERS } from '../lib/agents';

const keyName = (provider) => `api_key_${provider}`;
const FIELDS = [
  { name: 'brandVoice', label: 'Brand voice', placeholder: 'e.g. Friendly, expert, a little witty' },
  { name: 'targetAudience', label: 'Target audience', placeholder: 'e.g. Early-stage SaaS founders' },
];

function readSaved(name) {
  try { return localStorage.getItem(name) || ''; } catch { return ''; }
}
function writeSaved(name, value) {
  try { value ? localStorage.setItem(name, value) : localStorage.removeItem(name); } catch {}
}

export default function InputForm({ onSubmit, disabled }) {
  const [mode, setMode] = useState(BROWSER_MODE ? 'text' : 'url');
  const [form, setForm] = useState({ url: '', content: '', brandVoice: '', targetAudience: '', keyMessage: '', token: '' });
  const [remember, setRemember] = useState(true);
  const [provider, setProvider] = useState('gemini');
  const info = PROVIDERS[provider];

  useEffect(() => {
    if (!BROWSER_MODE) return;
    const p = readSaved('provider') === 'hf' ? 'hf' : 'gemini';
    setProvider(p);
    setForm((f) => ({ ...f, token: readSaved(keyName(p)) }));
  }, []);

  const pickProvider = (p) => {
    setProvider(p);
    setForm((f) => ({ ...f, token: readSaved(keyName(p)) }));
  };

  const change = (e) => setForm({ ...form, [e.target.name]: e.target.value });
  const submit = (e) => {
    e.preventDefault();
    if (BROWSER_MODE) {
      writeSaved(keyName(provider), remember ? form.token.trim() : '');
      writeSaved('provider', provider);
    }
    onSubmit({ ...form, provider, token: form.token.trim(), url: mode === 'url' ? form.url : '', content: mode === 'text' ? form.content : '' });
  };

  return (
    <form onSubmit={submit} className="card form">
      {BROWSER_MODE && (
        <div className="token-box">
          <div className="tabs" role="tablist" aria-label="AI provider">
            {Object.entries(PROVIDERS).map(([id, p]) => (
              <button key={id} type="button" className={provider === id ? 'tab active' : 'tab'} onClick={() => pickProvider(id)}>{p.label}</button>
            ))}
          </div>
          <label><span>{info.keyLabel}</span>
            <input type="password" name="token" value={form.token} onChange={change} required autoComplete="off" placeholder={info.placeholder} />
          </label>
          <p className="hint">
            <a href={info.keyUrl} target="_blank" rel="noreferrer">Get a key</a>. {info.keyHelp} The key is sent only to the provider, never to us.
          </p>
          <label className="check">
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            <span>Remember on this device</span>
          </label>
        </div>
      )}

      {!BROWSER_MODE && (
        <div className="tabs" role="tablist">
          <button type="button" className={mode === 'url' ? 'tab active' : 'tab'} onClick={() => setMode('url')}>Blog URL</button>
          <button type="button" className={mode === 'text' ? 'tab active' : 'tab'} onClick={() => setMode('text')}>Paste text</button>
        </div>
      )}

      {mode === 'url' ? (
        <label>Blog URL
          <input type="url" name="url" value={form.url} onChange={change} required placeholder="https://example.com/blog/post" />
        </label>
      ) : (
        <label><span>Article text</span>
          <textarea name="content" rows={6} value={form.content} onChange={change} required placeholder="Paste the blog post text here" />
        </label>
      )}

      <div className="row">
        {FIELDS.map((f) => (
          <label key={f.name}>{f.label}
            <input type="text" name={f.name} value={form[f.name]} onChange={change} required placeholder={f.placeholder} />
          </label>
        ))}
      </div>

      <label><span>Key message <span className="muted">(optional)</span></span>
        <textarea name="keyMessage" rows={2} value={form.keyMessage} onChange={change} placeholder="The one thing readers should remember" />
      </label>

      <button type="submit" className="primary" disabled={disabled}>
        {disabled ? 'Generating…' : 'Generate strategy'}
      </button>
    </form>
  );
}
