// The window says what is happening in the address: #say=... while it works, #fail=... if something went wrong.
const text = document.getElementById("text");
const slow = setTimeout(() => (text.textContent = "Still starting. The first time takes a little longer"), 8000);

function show() {
  const [, kind, message] = /^#(say|fail)=(.*)$/s.exec(location.hash) ?? [];
  if (!kind) return;
  clearTimeout(slow);
  document.body.className = kind === "fail" ? "failed" : "";
  text.textContent = decodeURIComponent(message);
}
addEventListener("hashchange", show);
show();
