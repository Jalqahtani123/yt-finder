// Before the first paint. Without a name in the address the page follows the system, see splash.css.
const theme = new URLSearchParams(location.search).get("theme");
if (/^(graphite|paper|forest|midnight-ink)$/.test(theme ?? "")) document.documentElement.dataset.theme = theme;
