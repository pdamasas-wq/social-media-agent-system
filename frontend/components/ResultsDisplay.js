import { useState } from 'react';

const PLATFORMS = [
  { key: 'linkedin', label: 'LinkedIn', cls: 'li' },
  { key: 'twitter', label: 'Twitter / X', cls: 'tw' },
  { key: 'instagram', label: 'Instagram', cls: 'ig' },
];

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="copy"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
    >
      {copied ? 'Copied' : 'Copy'}
    </button>
  );
}

export default function ResultsDisplay({ results }) {
  if (!results) return null;
  return (
    <section className="results">
      {results.meta?.mock && (
        <p className="notice">Mock mode: no Hugging Face token is configured, so these are placeholder outputs.</p>
      )}
      <div className="card">
        <h2>Chief Editor brief</h2>
        <pre>{results.analysis}</pre>
      </div>
      <div className="grid">
        {PLATFORMS.map((p) => (
          <div key={p.key} className={`card platform ${p.cls}`}>
            <div className="platform-head">
              <h3>{p.label}</h3>
              <CopyButton text={results.content[p.key]} />
            </div>
            <pre>{results.content[p.key]}</pre>
            <h4>Analytics</h4>
            <pre className="analytics">{results.analytics[p.key]}</pre>
          </div>
        ))}
      </div>
    </section>
  );
}
