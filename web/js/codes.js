// Recovery codes: shown once, with copy and download, and a tick before the person can carry on. Used after sign-up and from the Account page.
import { h, icon } from "./ui.js";

export function codesPanel(id, codes, { onDone, doneLabel = "I have saved them, continue", title = "Save your recovery codes" } = {}) {
  const text = `PranaSync recovery codes for ${id}\nEach code works once. Keep them somewhere safe and private.\n\n${codes.join("\n")}\n`;
  const msg = h("span", { class: "rc-msg", role: "status", "aria-live": "polite" });
  const ok = h("input", { type: "checkbox", id: "rc-ok" });
  const go = h("button", { class: "btn solid", type: "button", disabled: true, onclick: () => onDone && onDone() }, doneLabel);
  ok.addEventListener("change", () => { go.disabled = !ok.checked; });
  return h("div", { class: "rc-panel" },
    h("h2", null, title),
    h("p", { class: "sub" }, "If you ever lose your password, one of these codes lets you choose a new one. There is no email, so these are the only way back in. Each code works once, and we cannot show them again."),
    h("p", { class: "rc-id" }, "Your ID: ", h("b", { class: "mono" }, id)),
    h("ol", { class: "rc-list mono", "aria-label": "Your eight recovery codes" }, codes.map((c) => h("li", null, c))),
    h("div", { class: "rc-actions" },
      h("button", { class: "btn", type: "button", onclick: async () => { try { await navigator.clipboard.writeText(text); msg.textContent = "Copied."; } catch { msg.textContent = "Could not copy. Select the codes and copy them by hand."; } } }, "Copy"),
      h("button", { class: "btn", type: "button", onclick: () => { const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: "text/plain" })), download: `pranasync-recovery-codes-${id}.txt` }); document.body.append(a); a.click(); a.remove(); msg.textContent = "Downloaded."; } }, "Download as text"),
      msg),
    h("label", { class: "rc-ok" }, ok, " ", icon("shield", 15), " I have saved these codes somewhere safe."), go);
}
