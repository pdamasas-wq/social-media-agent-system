"""The campaign team. Each agent reuses BaseAgent's LLM plumbing, retries and mock mode."""
from agents.base import BaseAgent

from .platforms import PLATFORMS, platform_names


def _business_block(b) -> str:
    return f"""Business / brand: {b.business}
Website: {b.website or 'n/a'}
What we offer: {b.offer}
Target audience: {b.target_audience}
Brand voice: {b.brand_voice}
Campaign goal: {b.goal}
Duration: {b.weeks} weeks
Write everything in: {b.language}{_competitor_block(b)}"""


def _competitor_block(b) -> str:
    insights = (getattr(b, "competitor_insights", "") or "").strip()
    if not insights:
        return ""
    return f"""

Competitor best practices to adapt (from our competitor analysis - adapt them to our brand, never copy):
{insights}"""


class CampaignStrategistAgent(BaseAgent):
    """Head of social: sets the campaign idea, content pillars, platform roles and KPIs."""

    name = "Campaign Strategist"
    system_prompt = (
        "You are the head of organic social media growth. You plan campaigns that grow reach, "
        "followers and website traffic without paid ads. You are concrete and measurable."
    )
    temperature = 0.6
    max_tokens = 1800

    def plan(self, brief) -> str:
        return self.run(f"""Plan an organic (no paid ads) social media campaign.

{_business_block(brief)}
Networks: {platform_names(brief.platforms)}

Reply with short bullet points under these headings:
1. Campaign name and big idea (one line each)
2. 3-4 content pillars (what, why it earns reach, example topic)
3. Role of each network in the funnel (discovery / engagement / traffic) and posting frequency
4. Traffic plan: how each network sends people to the website (link placement, lead magnet, CTA)
5. Search & keywords: 8-12 keywords/hashtags to own
6. Weekly KPI targets per network (reach, engagement rate, link clicks, new followers)
7. Week-by-week phases (launch, build, convert)
8. If competitor practices are given: which ones we adapt, how we make them our own, and how we
   will know it worked""")

    def mock_response(self, user_prompt):
        return (
            "1. Campaign: \"30 Days of Quick Wins\" - daily, practical tips that link to a free guide\n"
            "2. Pillars: how-to tips; behind the scenes; customer stories; myths vs facts\n"
            "3. Roles: TikTok/Reels = discovery (5x/wk); LinkedIn = authority (3x/wk); Pinterest = traffic\n"
            "4. Traffic: free checklist on the website, link in bio / first comment, UTM-tagged\n"
            "5. Keywords: #quickwins #smallbusiness ...\n"
            "6. KPIs: +5% followers/wk, 4% engagement rate, 150 link clicks/wk\n"
            "7. Phases: W1 launch, W2-3 build, W4 convert\n[mock mode]"
        )


class PlatformCampaignAgent(BaseAgent):
    """One specialist per network: turns the strategy into a ready-to-post calendar."""

    temperature = 0.8
    max_tokens = 2500

    def __init__(self, platform_key: str, client=None):
        super().__init__(client)
        self.key = platform_key
        self.info = PLATFORMS[platform_key]

    @property
    def name(self):
        return f"{self.info['name']} Campaign Agent"

    @property
    def system_prompt(self):
        return (
            f"You are an expert {self.info['name']} organic growth specialist. You know what the "
            "algorithm rewards and write ready-to-publish content. Output only the calendar."
        )

    def calendar(self, brief, strategy: str, link: str) -> str:
        i = self.info
        return self.run(f"""Create a {brief.weeks}-week {i['name']} content calendar for this campaign,
{brief.posts_per_week} posts per week.

{_business_block(brief)}
Tracked website link for this network: {link or 'n/a'}
Formats available: {i['formats']}
Organic playbook: {i['playbook']}
Typical best times: {i['default_times']}

Campaign strategy:
{strategy}

For every post give:
Week X, Day, time - format - pillar
Hook: ...
Post/script: ... (ready to publish; for video give a short shot-by-shot script)
CTA + where the link goes: ...
Hashtags/keywords: ...

End with "Growth tactics:" - 3 network-specific tactics beyond posting (collabs, replies, SEO, etc.).""")

    def mock_response(self, user_prompt):
        return (
            f"Week 1, Tue, {self.info['default_times']} - post - how-to\n"
            "Hook: You're losing customers in the first 3 seconds.\n"
            "Post/script: ...\nCTA: Free checklist - link in bio\nHashtags: #quickwins\n\n"
            "Growth tactics:\n- Collab with 2 niche creators\n- Reply to 10 posts a day\n- Optimize profile keywords\n"
            f"[mock {self.info['name']} calendar]"
        )


class CommunityManagerAgent(BaseAgent):
    """Keeps the community engaged: daily routine, reply templates, collaborations, UGC."""

    name = "Community Manager"
    system_prompt = (
        "You are a community manager who grows accounts organically through engagement, "
        "partnerships and user-generated content."
    )
    temperature = 0.6
    max_tokens = 1500

    def playbook(self, brief, strategy: str) -> str:
        return self.run(f"""Write the engagement playbook for this campaign.

{_business_block(brief)}
Networks: {platform_names(brief.platforms)}

Campaign strategy:
{strategy}

Include, as short bullet points:
1. Daily 30-minute engagement routine (per network)
2. 5 reply templates (thank-you, question, objection, complaint, DM to the website)
3. Collaboration plan: types of creators/partners to approach and an outreach message
4. User-generated content / challenge idea with a hashtag
5. Cross-posting rules: how to repurpose one piece of content across all networks""")

    def mock_response(self, user_prompt):
        return (
            "1. Routine: reply to all comments in the first hour; 10 comments on niche accounts\n"
            "2. Templates: ...\n3. Collabs: micro-creators 5-50k followers\n"
            "4. UGC: #MyQuickWin challenge\n5. Repurpose: TikTok -> Reels -> Shorts -> Pinterest\n[mock mode]"
        )


class GrowthMonitorAgent(BaseAgent):
    """Reads performance numbers from every network and tells the team what to change."""

    name = "Growth Monitor"
    system_prompt = (
        "You are a social media performance analyst. You read the numbers honestly, find what "
        "drives organic reach and website traffic, and give specific next actions."
    )
    temperature = 0.3
    max_tokens = 1500

    def review(self, goal: str, language: str, table: str, notes: str) -> str:
        return self.run(f"""Review this organic social media performance.

Campaign goal: {goal}
Write in: {language}
Notes from the team: {notes or 'none'}

Metrics per network (rates already computed):
{table}

Reply under these headings:
1. Overall health (one line) and the best and worst network
2. Per network: diagnosis + 2 concrete changes for next week
3. Where to shift effort (more / less / stop)
4. 3 experiments to run next week, each with a success metric
5. Alerts (anything dropping or underperforming that needs attention now)""")

    def mock_response(self, user_prompt):
        return (
            "1. Health: growing; best = TikTok, worst = Facebook\n"
            "2. Per network: ...\n3. Shift: more short video, fewer link posts\n"
            "4. Experiments: ...\n5. Alerts: LinkedIn CTR below 0.5%\n[mock mode]"
        )


class CompetitorAnalystAgent(BaseAgent):
    """Studies competitors' social media, extracts what works and turns it into actions for us."""

    name = "Competitor Analyst"
    system_prompt = (
        "You are a competitive intelligence analyst for organic social media. You find the practices "
        "that make competitors grow and adapt them to another brand ethically: learn the pattern, "
        "never copy content. You separate observed facts from assumptions."
    )
    temperature = 0.5
    max_tokens = 2500

    def analyze(self, req, competitors_text: str) -> str:
        return self.run(f"""Analyze our competitors' organic social media and tell us what to adapt.

Our brand: {req.business}
What we offer: {req.offer}
Our audience: {req.target_audience}
Our networks: {platform_names(req.platforms)}
Write in: {req.language}

Competitors (with our observations, examples of their best posts, and website text where available):
{competitors_text}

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
6. What to watch weekly on competitors (checklist)""")

    def mock_response(self, user_prompt):
        return (
            "1. Competitor A: weekly behind-the-scenes Reels, strong hooks, link in bio to offers\n"
            "2. Common patterns: short video, customer stories, giveaways with partners\n"
            "3. Gaps: nobody does educational carousels or LinkedIn\n"
            "4. Adapt: behind-the-scenes Reels -> our baker's 5am routine -> Instagram/TikTok -> "
            "'How our sourdough is born' -> saves + profile visits\n"
            "5. Do not copy: aggressive discount posts\n6. Watch: new formats, top post each week\n[mock mode]"
        )
