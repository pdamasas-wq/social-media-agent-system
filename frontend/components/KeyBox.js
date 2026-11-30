import { useEffect, useState } from 'react';
import { PROVIDERS } from '../lib/agents';

const keyName = (provider) => `api_key_${provider}`;
function readSaved(name) {
  try { return localStorage.getItem(name) || ''; } catch { return ''; }
}
function writeSaved(name, value) {
  try { value ? localStorage.setItem(name, value) : localStorage.removeItem(name); } catch {}
}

// Browser mode only: the visitor's own AI key, shared by every tab.
export function useApiKey() {
  const [provider, setProviderState] = useState('gemini');
  const [token, setToken] = useState('');
  const [remember, setRemember] = useState(true);

  useEffect(() => {
    const p = readSaved('provider') === 'hf' ? 'hf' : 'gemini';
    setProviderState(p);
    setToken(readSaved(keyName(p)));
  }, []);

  const setProvider = (p) => { setProviderState(p); setToken(readSaved(keyName(p))); };
  const save = () => {
    writeSaved(keyName(provider), remember ? token.trim() : '');
    writeSaved('provider', provider);
    return { provider, token: token.trim() };
  };
  return { provider, setProvider, token, setToken, remember, setRemember, save };
}

export default function KeyBox({ k }) {
  const info = PROVIDERS[k.provider];
  return (
    <div className="card token-box">
      <div className="tabs" role="tablist" aria-label="AI provider">
        {Object.entries(PROVIDERS).map(([id, p]) => (
          <button key={id} type="button" className={k.provider === id ? 'tab active' : 'tab'} onClick={() => k.setProvider(id)}>{p.label}</button>
        ))}
      </div>
      <label><span>{info.keyLabel}</span>
        <input type="password" value={k.token} onChange={(e) => k.setToken(e.target.value)} autoComplete="off" placeholder={info.placeholder} />
      </label>
      <p className="hint">
        <a href={info.keyUrl} target="_blank" rel="noreferrer">Get a key</a>. {info.keyHelp} The key is sent only to the provider, never to us.
      </p>
      <label className="check">
        <input type="checkbox" checked={k.remember} onChange={(e) => k.setRemember(e.target.checked)} />
        <span>Remember on this device</span>
      </label>
    </div>
  );
}
