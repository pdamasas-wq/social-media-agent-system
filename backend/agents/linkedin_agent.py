from .platform_agent import PlatformAgent


class LinkedInAgent(PlatformAgent):
    platform = "LinkedIn"
    guidelines = (
        "Professional and insightful. Strong first line hook, short paragraphs, under 200 words, "
        "end with a question to drive comments, 3 relevant hashtags max."
    )
