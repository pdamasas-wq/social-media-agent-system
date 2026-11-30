from .base import BaseAgent


class PlatformAgent(BaseAgent):
    """Writes a post for one platform. Subclasses set `platform` and `guidelines`."""

    platform = ""
    guidelines = ""
    temperature = 0.8
    max_tokens = 1200

    @property
    def system_prompt(self):
        return f"You are an expert {self.platform} copywriter. Output only the post, no preamble."

    @property
    def name(self):
        return f"{self.platform} Agent"

    def generate_content(self, content, brand_voice, key_message, brief):
        return self.run(f"""Write a {self.platform} post.

Platform guidelines: {self.guidelines}
Brand voice: {brand_voice}
Key message: {key_message}

Chief editor's brief:
{brief}

Source content (excerpt):
\"\"\"
{content[:3000]}
\"\"\"""")

    def mock_response(self, user_prompt):
        return f"[mock {self.platform} post] Set HUGGINGFACE_API_TOKEN to generate a real post."
