import { useEffect, useState } from 'react';
import { BROWSER_MODE } from '../lib/mode';

const TOKEN_KEY = 'hf_token';
const FIELDS = [
  { name: 'brandVoice', label: 'Brand voice', placeholder: 'e.g. Friendly, expert, a little witty' },
  { name: 'targetAudience', label: 'Target audience', placeholder: 'e.g. Early-stage SaaS founders' },
];

function readSaved() {
  try { return localStorage.getItem(TOKEN_KEY) || ''; } catch { return ''; }
}
function writeSaved(token) {
  try { token ? localStorage.setItem(TOKEN_KEY, token) : localStorage.removeItem(TOKEN_KEY); } catch {}
}

export default function InputForm({ onSubmit, disabled }) {
  const [mode, setMode] = useState(BROWSER_MODE ? 'text' : 'url');
  const [form, setForm] = useState({ url: '', content: '', brandVoice: '', targetAudience: '', keyMessage: '', token: '' });
  const [remember, setRemember] = useState(true);

  useEffect(() => {
    if (!BROWSER_MODE) return;
    const saved = readSaved();
    if (saved) setForm((f) => ({ ...f, token: saved }));
  }, []);

  const change = (e) => setForm({ ...form, [e.target.name]: e.target.value });
  const submit = (e) => {
    e.preventDefault();
    if (BROWSER_MODE) writeSaved(remember ? form.token.trim() : '');
    onSubmit({ ...form, token: form.token.trim(), url: mode === 'url' ? form.url : '', content: mode === 'text' ? form.content : '' });
  };

  return (
    <form onSubmit={submit} className="card form">
      {BROWSER_MODE && (
        <div className="token-box">
          <label><span>Hugging Face token</span>
            <input type="password" name="token" value={form.token} onChange={change} required autoComplete="off" placeholder="hf_..." />
          </label>
          <p className="hint">
            Create one at <a href="https://huggingface.co/settings/tokens/new?tokenType=fineGrained" target="_blank" rel="noreferrer">huggingface.co/settings/tokens</a> with
            the &ldquo;Make calls to Inference Providers&rdquo; permission. It is sent only to Hugging Face.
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
