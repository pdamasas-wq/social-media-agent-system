from .platform_agent import PlatformAgent


class TwitterAgent(PlatformAgent):
    platform = "Twitter/X"
    guidelines = (
        "Write a thread of 3-5 tweets, each under 280 characters, numbered like 1/, 2/. "
        "Punchy first tweet. 1-2 hashtags total."
    )
    max_tokens = 450
