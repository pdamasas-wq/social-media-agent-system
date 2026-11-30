from .platform_agent import PlatformAgent


class InstagramAgent(PlatformAgent):
    platform = "Instagram"
    guidelines = (
        "Write a caption with an attention-grabbing first line, short lines, a few emojis, a call "
        "to action, and 8-12 hashtags at the end. Then add a line 'Visual idea:' describing the "
        "image or carousel to pair with it."
    )
