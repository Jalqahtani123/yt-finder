"""Synthetic creators for demo workspaces. Every name here is invented; no network is used."""

from __future__ import annotations

import random
from datetime import timedelta

from ..agents.transcripts import Transcript
from ..core.clock import utcnow
from ..db.models import Workspace
from ..discovery.source import ChannelData, SearchPage, VideoData
from ..youtube.quota import Bucket, QuotaTracker

FIRST = [
    "Amber",
    "Copper",
    "Drift",
    "Ember",
    "Fable",
    "Granite",
    "Hollow",
    "Indigo",
    "Juniper",
    "Kestrel",
    "Lantern",
    "Marble",
    "Nimbus",
    "Orchard",
    "Pepper",
    "Quarry",
    "Rowan",
    "Saffron",
    "Timber",
    "Umber",
    "Velvet",
    "Willow",
    "Yarrow",
    "Zephyr",
    "Birch",
    "Cinder",
    "Dapple",
    "Fennel",
]
SECOND = {
    "gaming": ["Blocks", "Plays", "Craft", "Raids", "Realms", "Duels", "Builds"],
    "indie_games": ["Plays", "Devlogs", "Pixels", "Arcade", "Quests", "Demos", "Loops"],
    "saas": ["Stack", "Tools", "Workflow", "Reviews", "Builds", "Labs", "Notes"],
    "ecommerce": ["Finds", "Unboxed", "Home", "Goods", "Picks", "Studio", "Table"],
    "custom": ["Studio", "Channel", "Notes", "Works", "Daily", "Room", "Club"],
}
TITLES = {
    "gaming": [
        "I survived 100 days on a new SMP",
        "This PvP server surprised me",
        "Lifesteal, but I have one heart",
        "Building a base nobody can raid",
        "Ranking every kit on the server",
        "The duel that ended the season",
        "We joined a server with 3 players",
        "Season 4 starts with a disaster",
    ],
    "indie_games": [
        "This tiny game made me cry",
        "Devlog 12: the combat finally works",
        "10 demos worth your time",
        "I played every farming game on sale",
        "One developer made all of this",
        "First hour, no commentary",
        "Why this puzzle game clicked",
        "Hidden gems from this month",
    ],
    "saas": [
        "I replaced four apps with one",
        "A calm setup for busy teams",
        "Automate your inbox in 12 minutes",
        "The honest review after 6 months",
        "Notes, tasks, calendar: my system",
        "Which plan is worth paying for",
        "Building an internal tool live",
        "Interview: how they got 1,000 users",
    ],
    "ecommerce": [
        "Everything I bought this month",
        "Unboxing small-shop orders",
        "Is the viral pan any good?",
        "Gift ideas that get used",
        "A tour of my tiny kitchen",
        "Five finds under twenty",
        "Testing the desk lamp everyone has",
        "Packing orders with me",
    ],
    "custom": [
        "What I learned this month",
        "A closer look at the details",
        "Answering your questions",
        "Starting from zero again",
        "The one I keep coming back to",
        "Behind the scenes",
        "Three things I would change",
        "A slow day in the studio",
    ],
}
SHORT_TITLES = ["wait for it #shorts", "nobody expected this #shorts", "30 seconds of chaos #shorts"]
PLACES = [
    ("US", "en"),
    ("US", "en"),
    ("GB", "en"),
    ("CA", "en"),
    ("AU", "en"),
    ("DE", "de"),
    ("BR", "pt"),
    ("ES", "es"),
    ("FR", "fr"),
    ("IN", "en"),
    ("PL", "pl"),
    ("NL", "en"),
]
COMMENTS = {
    "en": [
        "the ending got me",
        "how do you make this look easy",
        "been here since the first video",
        "can you do a part two please",
        "this helped me so much thank you",
        "that laugh at 4:12",
    ],
    "de": ["das war richtig gut", "bitte mehr davon", "ich habe so gelacht", "wann kommt der nächste teil"],
    "es": ["me encantó este video", "haz una segunda parte por favor", "muy buen trabajo como siempre"],
    "pt": ["esse vídeo ficou muito bom", "faz a parte dois por favor", "melhor canal do youtube"],
    "fr": ["super vidéo comme toujours", "vivement la suite", "merci pour les conseils"],
    "pl": ["świetny odcinek jak zawsze", "czekam na następną część", "dzięki za pomoc"],
}
BOT_COMMENTS = ["Nice video!!!", "Check my channel", "First", "Nice video!!!", "Promote it on my page", "Nice video!!!"]


SPEECH = {
    "en": "so today we are going to try something a little different and I honestly did not expect it to work "
    "but by the end you can see why people keep coming back to this one because every small choice matters",
    "de": "heute probieren wir etwas ganz anderes und ich habe ehrlich nicht erwartet dass es funktioniert aber am "
    "ende sieht man warum die leute immer wieder zurückkommen weil jede kleine entscheidung wichtig ist",
    "es": "hoy vamos a probar algo un poco diferente y sinceramente no esperaba que funcionara pero al final se "
    "entiende por qué la gente siempre vuelve porque cada pequeña decisión importa mucho",
    "pt": "hoje vamos tentar uma coisa um pouco diferente e sinceramente eu não esperava que funcionasse mas no "
    "final dá para ver por que as pessoas sempre voltam porque cada pequena escolha importa",
    "fr": "aujourd'hui on va essayer quelque chose d'un peu différent et honnêtement je ne pensais pas que ça "
    "marcherait mais à la fin on comprend pourquoi les gens reviennent parce que chaque choix compte",
    "pl": "dzisiaj spróbujemy czegoś trochę innego i szczerze nie spodziewałem się że to zadziała ale na "
    "końcu widać dlaczego ludzie zawsze wracają ponieważ każda mała decyzja ma znaczenie",
}


class DemoTranscripts:
    def __init__(self, workspace: Workspace) -> None:
        self.source = DemoSource(workspace)

    def fetch(self, video_id: str) -> Transcript | None:
        language = self.source.channel(video_id.rsplit("-v", 1)[0]).language
        text = " ".join([SPEECH.get(language, SPEECH["en"])] * 4)
        return Transcript(text, language, True, len(text.split()) / random.Random(video_id).randrange(110, 190) * 60)


class DemoSource:
    """Deterministic for a given workspace, query and run count."""

    def __init__(self, workspace: Workspace, quota: QuotaTracker | None = None) -> None:
        self.workspace, self.quota = workspace, quota
        self.preset = workspace.preset if workspace.preset in SECOND else "custom"

    def _spend(self, bucket: Bucket, units: int = 1) -> None:
        if self.quota:
            self.quota.spend(bucket, units)

    def search(self, text: str, region: str, language: str, page_token: str | None) -> SearchPage:
        self._spend(Bucket.SEARCH)
        page = int(page_token or 0)
        rng = random.Random(f"{text}|{region}|{page}")
        return SearchPage([f"demo-{rng.randrange(10**9):09d}" for _ in range(7)], str(page + 1))

    def channels(self, ids: list[str]) -> list[ChannelData]:
        if ids:
            self._spend(Bucket.GENERAL)
        return [self.channel(i) for i in ids]

    def channel(self, platform_id: str) -> ChannelData:
        rng = random.Random(platform_id)
        name = f"{rng.choice(FIRST)} {rng.choice(SECOND[self.preset])}"
        handle = "@" + name.lower().replace(" ", "") + str(rng.randrange(10, 99))
        country, language = rng.choice(PLACES)
        contact = ""
        if rng.random() < 0.7:
            contact += f"\nBusiness: hello@{handle[1:]}.example"
        if rng.random() < 0.5:
            contact += f"\nCommunity: https://discord.gg/{handle[1:]}"
        if rng.random() < 0.4:
            contact += f"\nInstagram: @{handle[1:]}"
        topic = rng.choice(self.workspace.keywords or ["new things"])
        subscribers = int(10 ** rng.uniform(3.2, 5.2))
        return ChannelData(
            platform_id=platform_id,
            title=name,
            handle=handle,
            description=f"I make videos about {topic}. New uploads most weeks.{contact}",
            url=f"https://example.com/demo/{handle[1:]}",
            country=country,
            language=language,
            subscribers=subscribers,
            total_views=subscribers * rng.randrange(20, 140),
            video_count=rng.randrange(30, 600),
            uploads_playlist=f"uploads-{platform_id}",
        )

    def channel_by_handle(self, handle: str) -> ChannelData | None:
        self._spend(Bucket.GENERAL)
        return self.channel(f"demo-{random.Random(handle).randrange(10**9):09d}")

    def recent_videos(self, channels: list[ChannelData], per_channel: int) -> dict[str, list[VideoData]]:
        if channels:
            self._spend(Bucket.GENERAL, len(channels) + 1 + len(channels) * per_channel // 50)
        return {c.platform_id: self.videos(c, per_channel) for c in channels}

    def videos(self, channel: ChannelData, count: int = 12) -> list[VideoData]:
        rng = random.Random(f"videos|{channel.platform_id}")
        suspicious = rng.random() < 0.14
        shorts_share = rng.choice([0.0, 0.1, 0.2, 0.3, 0.9])
        ratio = rng.uniform(0.004, 0.015) if suspicious else rng.uniform(0.05, 0.4)
        gap = rng.uniform(2, 9)
        published = utcnow() - timedelta(days=95 if rng.random() < 0.06 else rng.uniform(0.5, 9))
        extra = random.Random(f"extra|{channel.platform_id}")
        sponsor = extra.randrange(count) if extra.random() < 0.08 else -1
        friend = extra.randrange(count) if extra.random() < 0.3 else -1
        videos = []
        for index in range(count):
            short = rng.random() < shorts_share
            views = max(40, int(channel.subscribers * ratio * rng.uniform(0.5, 1.7)))
            engagement = rng.uniform(0.002, 0.008) if suspicious else rng.uniform(0.025, 0.08)
            title = rng.choice(SHORT_TITLES if short else TITLES[self.preset])
            videos.append(
                VideoData(
                    video_id=f"{channel.platform_id}-v{index}",
                    title=title,
                    description=f"{title}. Thanks for watching."
                    + (" Thanks to rival.example for sponsoring this one." if index == sponsor else "")
                    + (f" With @{extra.choice(FIRST).lower()}{extra.randrange(100, 999)}" if index == friend else ""),
                    published_at=published - timedelta(days=gap * index + rng.random()),
                    duration_seconds=rng.randrange(18, 58) if short else rng.randrange(420, 1500),
                    views=views,
                    likes=int(views * engagement * 0.9),
                    comments=int(views * engagement * 0.1),
                    language=channel.language,
                )
            )
        return videos

    def videos_by_id(self, ids: list[str]) -> dict[str, VideoData]:
        if ids:
            self._spend(Bucket.GENERAL)
        found = {}
        for video_id in ids:
            channel = self.channel(video_id.rsplit("-v", 1)[0])
            for video in self.videos(channel):
                if video.video_id == video_id:
                    code = channel.handle.strip("@")[:10].upper()  # the code the demo promos use
                    video.description += f"\nUse code {code}"
                    found[video_id] = video
        return found

    def top_comments(self, video_id: str) -> list[str]:
        self._spend(Bucket.GENERAL)
        platform_id = video_id.rsplit("-v", 1)[0]
        channel = self.channel(platform_id)
        if random.Random(f"videos|{platform_id}").random() < 0.14:
            return BOT_COMMENTS
        return COMMENTS.get(channel.language, COMMENTS["en"])

    def featured_channels(self, channel_id: str) -> list[str]:
        self._spend(Bucket.GENERAL)
        rng = random.Random(f"featured|{channel_id}")
        return [f"demo-{rng.randrange(10**9):09d}" for _ in range(3)]
