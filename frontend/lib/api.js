// In dev the backend runs on :8000. In the production build the backend serves this site,
// so requests go to the same origin (set NEXT_PUBLIC_API_URL="" at build time).
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

export async function generateStrategy(form) {
  const res = await fetch(`${API_URL}/generate-strategy`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      url: form.url || null,
      content: form.content || null,
      brand_voice: form.brandVoice,
      target_audience: form.targetAudience,
      key_message: form.keyMessage,
    }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg).join('; ')
      : data.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return data;
}

async function post(path, body) {
  const res = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join('; ') : data.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return data;
}

export function createCampaign(f) {
  return post('/campaign', {
    business: f.business, offer: f.offer, target_audience: f.targetAudience, brand_voice: f.brandVoice,
    goal: f.goal, website: f.website, platforms: f.platforms, weeks: f.weeks,
    posts_per_week: f.postsPerWeek, language: f.language,
    competitor_insights: f.competitorInsights || '',
  });
}

export function reviewCampaign(f) {
  return post('/campaign/review', { goal: f.goal, language: f.language, notes: f.notes, metrics: f.metrics });
}

export function analyzeCompetitors(f) {
  return post('/competitors', {
    business: f.business, offer: f.offer, target_audience: f.targetAudience,
    platforms: f.platforms, language: f.language, competitors: f.competitors,
  });
}
