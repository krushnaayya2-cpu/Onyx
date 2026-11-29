// Gives every visible interactive element a data-onyx-ref number and returns a
// compact, accessibility-style description of the page for the model.
() => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const s = getComputedStyle(el);
    return s.visibility !== "hidden" && s.display !== "none" && parseFloat(s.opacity || "1") > 0.05;
  };
  const clean = (t, n = 80) => (t || "").replace(/\s+/g, " ").trim().slice(0, n);
  const byId = (id) => (id ? document.getElementById(id) : null);
  const nameOf = (el) => {
    const aria = el.getAttribute("aria-label");
    if (aria) return clean(aria);
    const lb = el.getAttribute("aria-labelledby");
    if (lb) return clean(lb.split(/\s+/).map((i) => (byId(i) || {}).innerText || "").join(" "));
    if (el.labels && el.labels.length) return clean([...el.labels].map((l) => l.innerText).join(" "));
    const wrap = el.closest("label");
    if (wrap) return clean(wrap.innerText);
    if (el.placeholder) return clean(el.placeholder);
    if (el.tagName === "INPUT" && ["submit", "button", "reset"].includes(el.type)) return clean(el.value);
    if (el.title) return clean(el.title);
    if (el.alt) return clean(el.alt);
    const img = el.querySelector && el.querySelector("img[alt]");
    const txt = clean(el.innerText || el.textContent);
    if (txt) return txt;
    if (img) return clean(img.alt);
    return clean(el.name || el.id || "");
  };
  const group = (el) => {
    const fs = el.closest("fieldset");
    if (fs && fs.querySelector("legend")) return clean(fs.querySelector("legend").innerText);
    const rg = el.closest("[role=radiogroup]");
    if (rg) return clean(rg.getAttribute("aria-label") || "");
    return "";
  };
  const sel = 'a[href], button, input:not([type=hidden]), select, textarea, [role=button], [role=link], ' +
              '[role=checkbox], [role=radio], [role=textbox], [role=combobox], [role=tab], [role=menuitem], ' +
              '[role=switch], [contenteditable=true], summary';
  const forms = [...document.forms];
  const out = [];
  let i = 0;
  document.querySelectorAll("[data-onyx-ref]").forEach((e) => e.removeAttribute("data-onyx-ref"));
  for (const el of document.querySelectorAll(sel)) {
    if (!visible(el)) continue;
    i += 1;
    el.setAttribute("data-onyx-ref", String(i));
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute("type") || "").toLowerCase();
    const role = el.getAttribute("role") || (tag === "a" ? "link" : tag === "button" ? "button" :
      tag === "select" ? "combobox" : tag === "textarea" ? "textbox" :
      tag === "input" ? (["checkbox", "radio"].includes(type) ? type :
                         ["submit", "button", "reset", "image"].includes(type) ? "button" : "textbox") : tag);
    const form = el.form || el.closest("form");
    const item = {
      ref: i, tag, type, role, name: nameOf(el), group: group(el),
      required: !!el.required || el.getAttribute("aria-required") === "true",
      disabled: !!el.disabled, form: form ? forms.indexOf(form) : -1,
      field: el.getAttribute("name") || el.id || "",
      autocomplete: (el.getAttribute("autocomplete") || "").toLowerCase(),
    };
    if (type === "password") item.secret = true;
    else if ("value" in el && tag !== "button" && !["submit", "button", "checkbox", "radio", "reset", "image"].includes(type))
      item.value = clean(el.value, 200);  // (a checkbox's value attribute is not its state)
    if (type === "checkbox" || type === "radio") item.checked = !!el.checked;
    if (tag === "select") item.options = [...el.options].slice(0, 30).map((o) => clean(o.text, 40));
    if (tag === "a") item.href = el.href;
    if (tag === "button" || type === "submit" || type === "image") {
      item.submits = !!form && (tag !== "button" || (el.getAttribute("type") || "submit").toLowerCase() === "submit");
    }
    out.push(item);
  }
  const iframes = [...document.querySelectorAll("iframe")].map((f) => f.src || "");
  const body = document.body ? document.body.innerText : "";
  return {
    url: location.href, title: document.title, text: clean(body, 6000),
    elements: out, iframes, headings: [...document.querySelectorAll("h1,h2")].slice(0, 8).map((h) => clean(h.innerText)),
  };
}
