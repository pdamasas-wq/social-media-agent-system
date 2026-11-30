"""Every social network the campaign agents know about, with its organic-reach playbook."""

PLATFORMS = {
    "linkedin": {
        "name": "LinkedIn",
        "formats": "text posts, document carousels (PDF), short native video, polls, newsletters",
        "playbook": (
            "Dwell time and early comments drive reach. Hook in the first 2 lines, no outbound link in "
            "the post body (put it in the first comment), 3 hashtags max, end with a question. "
            "Personal profiles out-reach company pages: plan employee/founder posts."
        ),
        "default_times": "Tue-Thu 8-10am",
    },
    "twitter": {
        "name": "Twitter/X",
        "formats": "single posts, threads, quote posts, short video, replies to big accounts",
        "playbook": (
            "Replies and reposts in the first hour matter most. Threads for depth, 1-2 hashtags, "
            "link in the last tweet of a thread. Reply-guy strategy: thoughtful replies to larger "
            "accounts in the niche bring profile visits."
        ),
        "default_times": "Mon-Fri 9am-12pm",
    },
    "instagram": {
        "name": "Instagram",
        "formats": "Reels, carousels, Stories (polls, link stickers), collabs",
        "playbook": (
            "Reels reach non-followers; carousels drive saves and shares. Hook in the first 1-2 "
            "seconds / first slide, keyword-rich caption (Instagram search reads captions), 3-8 "
            "relevant hashtags, link in bio + Story link stickers for traffic. Use Collab posts."
        ),
        "default_times": "Mon-Fri 11am-1pm, 7-9pm",
    },
    "facebook": {
        "name": "Facebook",
        "formats": "Reels, link posts, Groups, Stories, events",
        "playbook": (
            "Meaningful conversations (comments, shares to Messenger) drive reach. Reels for "
            "discovery, Groups for community and traffic. Ask questions, reply to every comment."
        ),
        "default_times": "Wed-Fri 9am-1pm",
    },
    "tiktok": {
        "name": "TikTok",
        "formats": "short video (15-60s), photo carousels, Stitch/Duet, trends, series",
        "playbook": (
            "Watch time and rewatches decide distribution. Hook in the first second, on-screen text, "
            "trending sounds, keyword in caption and spoken (TikTok is a search engine). Post often "
            "and in numbered series; send traffic via bio link."
        ),
        "default_times": "Tue-Thu 6-10pm",
    },
    "youtube": {
        "name": "YouTube",
        "formats": "Shorts, long-form video, Community posts",
        "playbook": (
            "Search + suggested traffic. Keyword-first titles, strong thumbnail concept, chapters, "
            "links in description and pinned comment. Shorts feed discovery; long-form drives "
            "website clicks."
        ),
        "default_times": "Thu-Sat 12-4pm",
    },
    "pinterest": {
        "name": "Pinterest",
        "formats": "standard Pins, Idea Pins, boards",
        "playbook": (
            "A visual search engine with long-lived pins and the best outbound-click rate. Vertical "
            "2:3 images, keyword-rich titles/descriptions/board names, every Pin links to a page. "
            "Pin fresh images consistently."
        ),
        "default_times": "Fri-Sun 8-11pm",
    },
    "threads": {
        "name": "Threads",
        "formats": "text posts, short threads, images, topic tags",
        "playbook": (
            "Conversational, casual tone; replies drive reach. One topic tag per post, post daily, "
            "join conversations rather than broadcasting."
        ),
        "default_times": "Mon-Fri 7-9am",
    },
}


def platform_names(keys):
    return ", ".join(PLATFORMS[k]["name"] for k in keys)
