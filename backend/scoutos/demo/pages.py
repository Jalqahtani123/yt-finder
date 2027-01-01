"""Synthetic pages for demo browser sessions, served from memory on reserved .example hosts."""

from __future__ import annotations

from html import escape

from ..db.models import Creator, Entity

_STYLE = """
*{box-sizing:border-box}body{margin:0;font:16px/1.55 system-ui,sans-serif;color:#1c2430;background:#fff}
header{height:132px;background:linear-gradient(100deg,#c8dcff,#ffe1cc)}main{max-width:920px;margin:0 auto;padding:28px}
h1{margin:0;font-size:32px}.who{display:flex;gap:22px;align-items:center;margin-top:-64px}
.face{width:112px;height:112px;border-radius:50%;background:#257de0;color:#fff;font-size:44px;display:grid;
place-items:center;border:5px solid #fff}.meta{color:#5b6675}button{font:inherit;border:0;background:none;padding:0;
color:#1c2430;font-weight:600;cursor:pointer}dialog{border:0;border-radius:16px;padding:26px 30px;width:560px;
box-shadow:0 24px 70px #0004}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-top:28px}
.thumb{height:140px;border-radius:12px;background:#e7ecf3}.grid p{margin:8px 0;font-size:14px}
.links{max-width:460px;margin:60px auto;text-align:center}.links a{display:block;margin:14px 0;padding:15px;
border:1px solid #cdd5e0;border-radius:12px;color:inherit;text-decoration:none}
.ask{display:grid;gap:14px;max-width:460px;margin-top:26px}.ask label{display:grid;gap:6px;font-size:14px;color:#5b6675}
.ask input,.ask textarea{font:inherit;padding:10px 12px;border:1px solid #b9c2cf;border-radius:8px}
.ask button{justify-self:start;padding:10px 18px;border-radius:8px;background:#257de0;color:#fff}
.check{margin:30px auto;width:320px;padding:22px;border:1px solid #b9c2cf;border-radius:8px;text-align:left}
"""


class DemoSite:
    def __init__(self, creator: Creator) -> None:
        self.name = escape(creator.title)
        self.slug = creator.handle.lstrip("@") or f"creator{creator.id}"
        self.email = creator.email or f"booking@{self.slug}.example"
        self.description = escape(creator.description.split("\n")[0])
        self.subscribers = f"{creator.subscribers:,}"
        self.titles = [escape(v.title) for v in creator.videos[:6]]
        self.gated = creator.id % 4 == 0  # some link pages ask for a person first
        self.url = f"https://creators.example/@{self.slug}"

    def page(self, url: str) -> str | None:
        if url.startswith(self.url):
            return self._channel()
        if url.startswith(f"https://links.example/{self.slug}"):
            return self._links()
        return None

    def _channel(self) -> str:
        cards = "".join(f'<div><div class="thumb"></div><p>{t}</p></div>' for t in self.titles)
        return f"""<!doctype html><title>{self.name}</title><style>{_STYLE}</style><header></header><main>
<div class="who"><div class="face">{self.name[:1]}</div></div><h1>{self.name}</h1>
<p class="meta">@{self.slug} · {self.subscribers} subscribers</p>
<p>{self.description} <button aria-label="Show more about this channel"
onclick="document.querySelector('dialog').showModal()">...more</button></p>
<dialog><h2>About</h2><p>{self.description}</p><h3>Links</h3>
<p>All my links<br><a href="https://links.example/{self.slug}">links.example/{self.slug}</a></p>
<p>Community<br><a href="https://discord.gg/{self.slug}">discord.gg/{self.slug}</a></p></dialog>
<div class="grid">{cards}</div></main>"""

    def _links(self) -> str:
        links = f"""<a href="mailto:{self.email}">Business: {self.email}</a>
<a href="https://instagram.com/{self.slug}">Instagram</a><a href="{self.url}">Latest video</a>"""
        body = links
        if self.gated:
            body = f"""<div class="check" data-captcha><label><input type="checkbox" onclick="setTimeout(() => {{
document.querySelector('.check').remove(); document.querySelector('#rest').hidden = false}}, 400)">
Demo check: tick to show you are a person</label></div><div id="rest" hidden>{links}</div>"""
        return f"""<!doctype html><title>{self.name}'s links</title><style>{_STYLE}</style>
<div class="links"><div class="face" style="margin:0 auto 14px">{self.name[:1]}</div><h1>{self.name}</h1>{body}</div>"""


class DemoBusiness:
    """A small website for a demo place or company: a home page that links to a contact page."""

    def __init__(self, entity: Entity) -> None:
        self.name, self.about = escape(entity.title), escape(entity.subtitle or "Welcome")
        self.city = escape(entity.city)
        self.root = entity.url.rstrip("/")
        host = self.root.split("//")[-1].removeprefix("www.")
        self.email = (entity.contacts_json or {}).get("email") or f"hello@{host}"
        self.slug = host.split(".")[0]

    def page(self, url: str) -> str | None:
        path = url.removeprefix(self.root).split("?")[0].rstrip("/")
        if not url.startswith(self.root) or path not in ("", "/contact", "/thanks"):
            return None
        if path == "/thanks":
            return f"<!doctype html><title>{self.name}</title><style>{_STYLE}</style><main><h1>Thank you</h1></main>"
        body = f"""<p>{self.about} in {self.city}.</p><p><a href="{self.root}/contact">Contact us</a></p>
<div class="grid"><div class="thumb"></div><div class="thumb"></div><div class="thumb"></div></div>"""
        if path:
            body = f"""<h2>Contact</h2><p>Write to <a href="mailto:{self.email}">{self.email}</a></p>
<p><a href="https://instagram.com/{self.slug}">Instagram</a></p>
<form method="post" action="{self.root}/thanks" class="ask"><label>Your email<input name="email" type="email"></label>
<label>Message<textarea name="message" rows="3"></textarea></label><button>Send message</button></form>"""
        return f"""<!doctype html><title>{self.name}</title><style>{_STYLE}</style><header></header><main>
<h1>{self.name}</h1>{body}</main>"""
