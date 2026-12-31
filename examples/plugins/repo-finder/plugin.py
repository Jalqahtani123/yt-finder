from scoutos_sdk import Entity, Plugin, PluginError


class RepoFinder(Plugin):
    def _get(self, path, **params):
        headers = {"Accept": "application/vnd.github+json"}
        if self.config.get("token"):
            headers["Authorization"] = f"Bearer {self.config['token']}"
        answer = self.http.get(f"https://api.github.com{path}", params=params, headers=headers)
        if answer.status == 401:
            raise PluginError("GitHub refused the token")
        if answer.status in (403, 429):
            raise PluginError("GitHub's hourly limit is used up. Add a token or wait")
        return answer.raise_for_status().json()

    def test(self):
        left = self._get("/rate_limit")["resources"]["search"]["remaining"]
        return f"Connected. {left} searches left this minute"

    def search(self, query):
        text = f"{query['query']} stars:>={query['min_stars']}"
        for repo in self._get("/search/repositories", q=text, per_page=30)["items"]:
            yield Entity(
                "product",
                repo["id"],
                repo["name"],
                subtitle=repo["description"] or "",
                url=repo["homepage"] or repo["html_url"],
                attributes={
                    "stars": repo["stargazers_count"],
                    "language": repo["language"] or "",
                    "topics": repo["topics"],
                },
            )
