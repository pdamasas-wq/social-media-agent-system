// Browser version of the campaign agents. Mirrors backend/campaign/*.py so the free static
// Space can run campaigns with the visitor's own key.
import { HF_MODEL, makeCaller } from './agents';

export const CAMPAIGN_PLATFORMS = {
  linkedin: { name: 'LinkedIn', formats: 'text posts, document carousels (PDF), short native video, polls, newsletters', playbook: 'Dwell time and early comments drive reach. Hook in the first 2 lines, no outbound link in the post body (put it in the first comment), 3 hashtags max, end with a question. Personal profiles out-reach company pages: plan employee/founder posts.', times: 'Tue-Thu 8-10am' },
  twitter: { name: 'Twitter/X', formats: 'single posts, threads, quote posts, short video, replies to big accounts', playbook: 'Replies and reposts in the first hour matter most. Threads for depth, 1-2 hashtags, link in the last tweet of a thread. Reply-guy strategy: thoughtful replies to larger accounts in the niche bring profile visits.', times: 'Mon-Fri 9am-12pm' },
  instagram: { name: 'Instagram', formats: 'Reels, carousels, Stories (polls, link stickers), collabs', playbook: 'Reels reach non-followers; carousels drive saves and shares. Hook in the first 1-2 seconds / first slide, keyword-rich caption (Instagram search reads captions), 3-8 relevant hashtags, link in bio + Story link stickers for traffic. Use Collab posts.', times: 'Mon-Fri 11am-1pm, 7-9pm' },
  facebook: { name: 'Facebook', formats: 'Reels, link posts, Groups, Stories, events', playbook: 'Meaningful conversations (comments, shares to Messenger) drive reach. Reels for discovery, Groups for community and traffic. Ask questions, reply to every comment.', times: 'Wed-Fri 9am-1pm' },
  tiktok: { name: 'TikTok', formats: 'short video (15-60s), photo carousels, Stitch/Duet, trends, series', playbook: 'Watch time and rewatches decide distribution. Hook in the first second, on-screen text, trending sounds, keyword in caption and spoken (TikTok is a search engine). Post often and in numbered series; send traffic via bio link.', times: 'Tue-Thu 6-10pm' },
  youtube: { name: 'YouTube', formats: 'Shorts, long-form video, Community posts', playbook: 'Search + suggested traffic. Keyword-first titles, strong thumbnail concept, chapters, links in description and pinned comment. Shorts feed discovery; long-form drives website clicks.', times: 'Thu-Sat 12-4pm' },
  pinterest: { name: 'Pinterest', formats: 'standard Pins, Idea Pins, boards', playbook: 'A visual search engine with long-lived pins and the best outbound-click rate. Vertical 2:3 images, keyword-rich titles/descriptions/board names, every Pin links to a page. Pin fresh images consistently.', times: 'Fri-Sun 8-11pm' },
  threads: { name: 'Threads', formats: 'text posts, short threads, images, topic tags', playbook: 'Conversational, casual tone; replies drive reach. One topic tag per post, post daily, join conversations rather than broadcasting.', times: 'Mon-Fri 7-9am' },
};

const names = (keys) => keys.map((k) => CAMPAIGN_PLATFORMS[k].name).join(', ');

export function slugify(text) {
  return ((text || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60)) || 'campaign';
}

export function utmLink(website, platform, campaign) {
  const url = new URL(website.includes('://') ? website : `https://${website}`);
  url.searchParams.set('utm_source', platform);
  url.searchParams.set('utm_medium', 'organic_social');
  url.searchParams.set('utm_campaign', slugify(campaign));
  return url.toString();
}

const rate = (n, d) => (d ? Math.round((10000 * n) / d) / 100 : null);

export function computeKpis(rows) {
  const kpis = rows.map((r) => ({
    ...r,
    engagement_rate: rate(r.engagements || 0, r.reach || 0),
    click_through_rate: rate(r.link_clicks || 0, r.reach || 0),
    follower_growth: rate(r.new_followers || 0, Math.max((r.followers || 0) - (r.new_followers || 0), 0)),
    reach_per_post: r.posts ? Math.round(r.reach / r.posts) : null,
  }));
  const sum = (k) => rows.reduce((a, r) => a + (r[k] || 0), 0);
  const totals = { reach: sum('reach'), engagements: sum('engagements'), link_clicks: sum('link_clicks'), new_followers: sum('new_followers') };
  totals.click_through_rate = rate(totals.link_clicks, totals.reach);
  return { kpis, totals };
}

function kpiTable(kpis) {
  const f = (v, pct) => (v == null ? 'n/a' : pct ? `${v}%` : String(v));
  return kpis.map((k) => `- ${k.platform}: followers ${k.followers || 0} (+${k.new_followers || 0}, growth ${f(k.follower_growth, 1)}), posts ${k.posts || 0}, reach ${k.reach || 0} (${f(k.reach_per_post)}/post), engagement rate ${f(k.engagement_rate, 1)}, link clicks ${k.link_clicks || 0} (CTR ${f(k.click_through_rate, 1)})`).join('\n');
}

const businessBlock = (b) => `Business / brand: ${b.business}
Website: ${b.website || 'n/a'}
What we offer: ${b.offer}
Target audience: ${b.targetAudience}
Brand voice: ${b.brandVoice}
Campaign goal: ${b.goal}
Duration: ${b.weeks} weeks
Write everything in: ${b.language}${competitorBlock(b)}`;

function competitorBlock(b) {
  const insights = (b.competitorInsights || '').trim();
  if (!insights) return '';
  return `

Competitor best practices to adapt (from our competitor analysis - adapt them to our brand, never copy):
${insights.slice(0, 8000)}`;
}

export async function runCampaign({ provider = 'gemini', token, onStep = () => {}, ...b }) {
  const call = makeCaller(provider, token);

  onStep('Campaign Strategist is planning the campaign…');
  const strategy = await call({
    system: 'You are the head of organic social media growth. You plan campaigns that grow reach, followers and website traffic without paid ads. You are concrete and measurable.',
    temperature: 0.6,
    maxTokens: 1800,
    user: `Plan an organic (no paid ads) social media campaign.

${businessBlock(b)}
Networks: ${names(b.platforms)}

Reply with short bullet points under these headings:
1. Campaign name and big idea (one line each)
2. 3-4 content pillars (what, why it earns reach, example topic)
3. Role of each network in the funnel (discovery / engagement / traffic) and posting frequency
4. Traffic plan: how each network sends people to the website (link placement, lead magnet, CTA)
5. Search & keywords: 8-12 keywords/hashtags to own
6. Weekly KPI targets per network (reach, engagement rate, link clicks, new followers)
7. Week-by-week phases (launch, build, convert)
8. If competitor practices are given: which ones we adapt, how we make them our own, and how we
   will know it worked`,
  });

  const campaignName = `${b.business} organic`;
  const links = b.website ? Object.fromEntries(b.platforms.map((p) => [p, utmLink(b.website, p, campaignName)])) : {};

  onStep(`${b.platforms.length} network agents and the Community Manager are working…`);
  const [calendars, community] = await Promise.all([
    Promise.all(b.platforms.map((p) => {
      const i = CAMPAIGN_PLATFORMS[p];
      return call({
        system: `You are an expert ${i.name} organic growth specialist. You know what the algorithm rewards and write ready-to-publish content. Output only the calendar.`,
        temperature: 0.8,
        maxTokens: 2500,
        user: `Create a ${b.weeks}-week ${i.name} content calendar for this campaign,
${b.postsPerWeek} posts per week.

${businessBlock(b)}
Tracked website link for this network: ${links[p] || 'n/a'}
Formats available: ${i.formats}
Organic playbook: ${i.playbook}
Typical best times: ${i.times}

Campaign strategy:
${strategy}

For every post give:
Week X, Day, time - format - pillar
Hook: ...
Post/script: ... (ready to publish; for video give a short shot-by-shot script)
CTA + where the link goes: ...
Hashtags/keywords: ...

End with "Growth tactics:" - 3 network-specific tactics beyond posting (collabs, replies, SEO, etc.).`,
      });
    })),
    call({
      system: 'You are a community manager who grows accounts organically through engagement, partnerships and user-generated content.',
      temperature: 0.6,
      maxTokens: 1500,
      user: `Write the engagement playbook for this campaign.

${businessBlock(b)}
Networks: ${names(b.platforms)}

Campaign strategy:
${strategy}

Include, as short bullet points:
1. Daily 30-minute engagement routine (per network)
2. 5 reply templates (thank-you, question, objection, complaint, DM to the website)
3. Collaboration plan: types of creators/partners to approach and an outreach message
4. User-generated content / challenge idea with a hashtag
5. Cross-posting rules: how to repurpose one piece of content across all networks`,
    }),
  ]);

  return {
    strategy,
    calendars: Object.fromEntries(b.platforms.map((p, i) => [p, calendars[i]])),
    community,
    tracking_links: links,
    meta: { model: provider === 'hf' ? HF_MODEL : 'Google Gemini', mock: false, utm_campaign: slugify(campaignName), platforms: b.platforms, weeks: b.weeks },
  };
}

export async function runReview({ provider = 'gemini', token, onStep = () => {}, goal, language, notes, metrics }) {
  const call = makeCaller(provider, token);
  const { kpis, totals } = computeKpis(metrics);
  onStep('Growth Monitor is reviewing the numbers…');
  const review = await call({
    system: 'You are a social media performance analyst. You read the numbers honestly, find what drives organic reach and website traffic, and give specific next actions.',
    temperature: 0.3,
    maxTokens: 1500,
    user: `Review this organic social media performance.

Campaign goal: ${goal}
Write in: ${language}
Notes from the team: ${notes || 'none'}

Metrics per network (rates already computed):
${kpiTable(kpis)}

Reply under these headings:
1. Overall health (one line) and the best and worst network
2. Per network: diagnosis + 2 concrete changes for next week
3. Where to shift effort (more / less / stop)
4. 3 experiments to run next week, each with a success metric
5. Alerts (anything dropping or underperforming that needs attention now)`,
  });
  return { kpis, totals, review, meta: { model: provider === 'hf' ? HF_MODEL : 'Google Gemini', mock: false } };
}

export async function runCompetitors({ provider = 'gemini', token, onStep = () => {}, ...req }) {
  const call = makeCaller(provider, token);
  onStep('Competitor Analyst is studying your competitors…');
  const text = req.competitors.map((c) => `### ${c.name}
Website: ${c.website || 'n/a'}
Profiles: ${c.handles || 'n/a'}
Our observations / their best posts:
${(c.notes || '').trim() || 'none given'}`).join('\n\n');
  const analysis = await call({
    system: 'You are a competitive intelligence analyst for organic social media. You find the practices that make competitors grow and adapt them to another brand ethically: learn the pattern, never copy content. You separate observed facts from assumptions.',
    temperature: 0.5,
    maxTokens: 2500,
    user: `Analyze our competitors' organic social media and tell us what to adapt.

Our brand: ${req.business}
What we offer: ${req.offer}
Our audience: ${req.targetAudience}
Our networks: ${names(req.platforms)}
Write in: ${req.language}

Competitors (with our observations, examples of their best posts, and website text where available):
${text}

Base the analysis on the observations given. Where you rely on general knowledge of the competitor
or the industry instead, mark it "(assumption - verify)".

Reply under these headings:
1. Per competitor: what works (formats, hooks, themes, posting rhythm, community tactics, how they
   drive traffic), and their weak spots
2. Common winning patterns across competitors
3. Gaps and opportunities nobody covers well
4. Adapt for us: 5-8 practices, each as "Practice -> how we do it in our own voice -> network ->
   first post idea -> metric to judge it after 2 weeks"
5. Do not copy: what would hurt our brand or not fit us
6. What to watch weekly on competitors (checklist)`,
  });
  return { analysis, competitors: req.competitors.map((c) => c.name), meta: { model: provider === 'hf' ? HF_MODEL : 'Google Gemini', mock: false, websites_read: 0 } };
}
