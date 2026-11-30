const pct = (v) => (v == null ? '–' : `${v}%`);

export default function ReviewResults({ results }) {
  if (!results) return null;
  const t = results.totals;
  return (
    <section className="results">
      {results.meta?.mock && <p className="notice">Mock mode: no model token is configured, so the review text is a placeholder. The KPIs are real.</p>}
      <div className="stats">
        <div className="stat"><span>Total reach</span><strong>{t.reach.toLocaleString()}</strong></div>
        <div className="stat"><span>Engagements</span><strong>{t.engagements.toLocaleString()}</strong></div>
        <div className="stat"><span>Website clicks</span><strong>{t.link_clicks.toLocaleString()}</strong></div>
        <div className="stat"><span>New followers</span><strong>{t.new_followers.toLocaleString()}</strong></div>
        <div className="stat"><span>Click-through</span><strong>{pct(t.click_through_rate)}</strong></div>
      </div>
      <div className="card table-wrap">
        <table className="metrics">
          <thead>
            <tr><th>Network</th><th>Engagement rate</th><th>CTR</th><th>Follower growth</th><th>Reach / post</th></tr>
          </thead>
          <tbody>
            {results.kpis.map((k) => (
              <tr key={k.platform}>
                <td>{k.platform}</td><td>{pct(k.engagement_rate)}</td><td>{pct(k.click_through_rate)}</td>
                <td>{pct(k.follower_growth)}</td><td>{k.reach_per_post ?? '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h2>Growth Monitor report</h2>
        <pre>{results.review}</pre>
      </div>
    </section>
  );
}
