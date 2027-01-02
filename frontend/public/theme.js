// Runs before the first paint, so the saved theme never flashes. It is a file of its own because the server's security
// policy does not allow scripts inside the page.
(function () {
  var themes = ["graphite", "paper", "forest", "midnight-ink"];
  var root = document.documentElement;
  var brief = location.pathname.indexOf("/b/") === 0; // a shared brief starts like paper and has a choice of its own
  var theme, density;
  try {
    theme = localStorage.getItem(brief ? "scoutos.brief.theme" : "scoutos.theme");
    if (!theme && !brief) {
      // Until version 1.1 there was one light and one dark look.
      var old = localStorage.getItem("scoutos-theme") || localStorage.getItem("theme");
      theme = old === "light" ? "paper" : old === "dark" ? "graphite" : null;
      if (theme) localStorage.setItem("scoutos.theme", theme);
      localStorage.removeItem("scoutos-theme");
    }
    density = localStorage.getItem("scoutos.density");
  } catch { /* storage is blocked: follow the system */ }
  if (themes.indexOf(theme) < 0) theme = brief || matchMedia("(prefers-color-scheme: light)").matches ? "paper" : "graphite";
  root.dataset.theme = theme;
  root.dataset.density = density === "compact" ? "compact" : "comfortable";
  root.style.colorScheme = theme === "paper" ? "light" : "dark";
})();
