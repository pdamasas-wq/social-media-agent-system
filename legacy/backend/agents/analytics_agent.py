from .base import BaseAgent


class AnalyticsAgent(BaseAgent):
    name = "Analytics Agent"
    system_prompt = "You are a social media analyst. You give short, actionable, honest assessments."
    temperature = 0.3
    max_tokens = 800

    def analyze_content(self, post, platform, brand_voice):
        return self.run(f"""Evaluate this {platform} post.

Intended brand voice: {brand_voice}

Post:
\"\"\"
{post}
\"\"\"

Reply in exactly this format:
Engagement score: X/10
Brand voice alignment: X/10
Best time to post: ...
Improvements:
- ...
- ...""")

    def mock_response(self, user_prompt):
        return (
            "Engagement score: 7/10\nBrand voice alignment: 8/10\n"
            "Best time to post: Tue-Thu, 9-11am local time\n"
            "Improvements:\n- Sharpen the hook\n- Add a concrete statistic\n"
            "[mock mode]"
        )
