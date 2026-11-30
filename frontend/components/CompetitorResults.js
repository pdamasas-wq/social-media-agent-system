import CopyButton from './CopyButton';

export default function CompetitorResults({ results, onUse }) {
  if (!results) return null;
  return (
    <section className="results">
      {results.meta?.mock && <p className="notice">Mock mode: no model token is configured, so this is a placeholder analysis.</p>}
      <div className="card">
        <div className="platform-head">
          <h2>Competitor best practices: {results.competitors.join(', ')}</h2>
          <CopyButton text={results.analysis} />
        </div>
        <pre>{results.analysis}</pre>
      </div>
      {onUse && (
        <div className="card use-box">
          <p>Next: build a campaign that adapts these practices to your brand.</p>
          <button type="button" className="primary" onClick={() => onUse(results)}>Use in campaign →</button>
        </div>
      )}
    </section>
  );
}
