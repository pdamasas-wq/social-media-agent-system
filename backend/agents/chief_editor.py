from .base import BaseAgent


class ChiefEditorAgent(BaseAgent):
    name = "Chief Editor"
    system_prompt = (
        "You are the chief editor of a social media team. You read source content and write a "
        "concise strategic brief that platform specialists will follow."
    )
    temperature = 0.5
    max_tokens = 1200

    def analyze_content(self, content, brand_voice, target_audience, key_message):
        return self.run(f"""Analyze this blog content and write a strategic brief.

Brand voice: {brand_voice}
Target audience: {target_audience}
Key message to emphasize: {key_message}

Content:
\"\"\"
{content}
\"\"\"

Provide, using short bullet points:
1. Key themes and messages
2. Emotional tone
3. Viral potential (1-10) with a one-line reason
4. Which platforms (LinkedIn, Twitter/X, Instagram) suit this best, and why
5. Specific angle each platform specialist should take""")

    def mock_response(self, user_prompt):
        return (
            "1. Key themes: practical tips, measurable outcomes\n"
            "2. Tone: optimistic, confident\n"
            "3. Viral potential: 6/10 - useful but niche\n"
            "4. Platforms: LinkedIn (primary), Twitter/X, Instagram\n"
            "5. Angles: LinkedIn = lessons learned; X = punchy thread; Instagram = visual checklist\n"
            "[mock mode - set HUGGINGFACE_API_TOKEN for real output]"
        )
