// Reads a page the way a person names things on it: role, visible name, and the
// dialog, row or section an element sits in. Shared by the recorder, which
// describes what was used, and by Screen, which lists what can be used.
(() => {
  if (window.__effectport) return;
  const LIMIT = 160;
  const CONTROL = [
    "a[href]", "button", "input:not([type=hidden])", "select", "textarea", "summary",
    ...["button", "link", "menuitem", "menuitemradio", "menuitemcheckbox", "option", "tab",
      "switch", "checkbox", "radio", "combobox", "textbox", "searchbox", "spinbutton",
    ].map((role) => `[role=${role}]`), "[contenteditable=true]",
  ].join(",");
  const ROW = "tr,li,[role=row],[role=listitem],article";
  const DIALOG = "dialog,[role=dialog],[role=alertdialog]";
  const clean = (text) => (text || "").replace(/\s+/g, " ").trim();

  const visible = (el) => {
    if (!el.isConnected || el.closest("[aria-hidden=true],[inert]")) return false;
    if (el.checkVisibility && !el.checkVisibility({ visibilityProperty: true })) return false;
    const box = el.getBoundingClientRect();
    return box.width > 0 && box.height > 0;
  };

  // Text as shown, without the contents of controls nested inside it.
  const words = (node, skip) => {
    if (!node || node === skip) return "";
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE) return "";
    if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SELECT|TEXTAREA|SVG)$/i.test(node.tagName)) return "";
    if (node.getAttribute("aria-hidden") === "true") return "";
    if (node.tagName === "IMG") return ` ${node.alt || ""} `;
    const inner = [...node.childNodes].map((child) => words(child, skip)).join("");
    return getComputedStyle(node).display.startsWith("inline") ? inner : ` ${inner} `;
  };

  const role = (el) => {
    const given = el.getAttribute("role");
    if (given) return given.split(" ")[0];
    const tag = el.tagName;
    if (tag === "A") return "link";
    if (tag === "BUTTON" || tag === "SUMMARY") return "button";
    if (tag === "SELECT") return "combobox";
    if (tag === "TEXTAREA" || el.isContentEditable) return "textbox";
    if (tag === "INPUT") {
      return { checkbox: "checkbox", radio: "radio", submit: "button", button: "button",
        reset: "button", image: "button", file: "file", search: "searchbox",
        number: "spinbutton" }[el.type] || (el.list ? "combobox" : "textbox");
    }
    return "item";
  };

  const isField = (el) => /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) || el.isContentEditable;

  const name = (el) => {
    const ids = el.getAttribute("aria-labelledby");
    const parts = [
      () => ids && ids.split(/\s+/).map((id) => words(document.getElementById(id), el)).join(" "),
      () => el.getAttribute("aria-label"),
      () => el.labels && [...el.labels].map((label) => words(label, el)).join(" "),
      () => (/^(submit|button|reset)$/.test(el.type) && el.tagName === "INPUT" ? el.value : ""),
      () => (isField(el) ? "" : words(el)),
      () => el.getAttribute("placeholder"),
      () => el.getAttribute("title"),
      () => { const svg = el.querySelector?.("svg title"); return svg && svg.textContent; },
      () => isField(el) && el.getAttribute("name"),
    ];
    for (const part of parts) {
      const text = clean(part());
      if (text) return text.slice(0, LIMIT);
    }
    return "";
  };

  const heading = (el) => {
    const found = el.querySelector("h1,h2,h3,h4,legend,[role=heading]");
    return found ? clean(words(found)) : "";
  };

  // Where the element sits. A row's text tells two "Delete" buttons apart.
  const place = (el) => {
    const found = [];
    const row = el.parentElement?.closest(ROW);
    if (row) {
      const text = clean(words(row)).slice(0, LIMIT);
      if (text && text !== name(el)) found.push(`row "${text}"`);
    }
    const dialog = el.closest(DIALOG);
    if (dialog) found.push(`dialog "${clean(dialog.getAttribute("aria-label")) || heading(dialog)}"`);
    else {
      const group = el.closest("fieldset,section,form,nav,aside,[role=region],[role=group]");
      const text = group && (clean(group.getAttribute("aria-label")) || heading(group));
      if (text) found.push(`section "${text.slice(0, 60)}"`);
    }
    return found.join(" in ");
  };

  const value = (el) => {
    if (el.tagName === "SELECT") return clean(el.selectedOptions[0]?.textContent);
    if (el.isContentEditable) return clean(el.textContent);
    return "value" in el && /^(INPUT|TEXTAREA)$/.test(el.tagName) ? el.value : "";
  };

  const checked = (el) => {
    const r = role(el);
    if (!/^(checkbox|radio|switch|menuitemcheckbox|menuitemradio)$/.test(r)) return null;
    return "checked" in el ? el.checked : el.getAttribute("aria-checked") === "true";
  };

  // A "show password" button turns the field into plain text, so remember what it was.
  const masked = new WeakSet();
  // Observe type changes even before the first interaction or screen read.
  const remember = records => {
    for (const {target, oldValue} of records) {
      if (target.type === "password" || oldValue?.toLowerCase() === "password")
        masked.add(target);
    }
  };
  const types = new MutationObserver(remember);
  types.observe(document, {subtree: true, attributes: true,
    attributeFilter: ["type"], attributeOldValue: true});
  const isSecret = (el) => {
    remember(types.takeRecords());
    if (el.type === "password") masked.add(el);
    return masked.has(el) || /(^|\s)(current-password|new-password|one-time-code|cc-[a-z-]+)(\s|$)/i
      .test(el.getAttribute("autocomplete") || "");
  };

  const describe = (el) => {
    const secret = isSecret(el);
    const out = { role: role(el), name: name(el), in: place(el) };
    if (isField(el) && !/^(checkbox|radio|submit|button|reset|file|image)$/.test(el.type)) {
      out.value = secret ? "" : value(el);
      if (secret) out.secret = true;
    }
    if (checked(el) !== null) out.checked = checked(el);
    if (el.tagName === "SELECT") {
      out.options = [...el.options].map((option) => clean(option.textContent)).slice(0, 40);
    }
    if (el.matches(":disabled,[aria-disabled=true]")) out.disabled = true;
    if (el.getAttribute("aria-expanded")) out.expanded = el.getAttribute("aria-expanded") === "true";
    if (el.getAttribute("aria-current") || el.getAttribute("aria-selected") === "true") out.current = true;
    return out;
  };

  // Frameworks attach handlers we cannot see. A pointer cursor that starts at an
  // element is the visible sign that the element itself can be clicked.
  const clickable = (el) => el.matches(CONTROL) || (
    getComputedStyle(el).cursor === "pointer"
    && (!el.parentElement || getComputedStyle(el.parentElement).cursor !== "pointer")
    && !el.closest("label"));

  const control = (start) => {
    for (let el = start; el && el !== document.documentElement; el = el.parentElement) {
      if (el.matches("label") && el.control) return el.control;
      if (clickable(el)) return el;
    }
    return null;
  };

  // While a modal dialog is open, only its contents and floating menus can be used. Apps
  // also give this role to small boxes, such as suggestions, that block nothing.
  const scope = () => {
    const open = [...document.querySelectorAll(DIALOG)].filter((el) => visible(el)
      && (el.getAttribute("aria-modal") === "true" || (el.tagName === "DIALOG" && el.matches(":modal"))));
    return open.length ? open[open.length - 1] : document.body;
  };
  const inScope = (el, top) => top === document.body || top.contains(el)
    || !!el.closest("[role=listbox],[role=menu],[data-radix-popper-content-wrapper]");

  const refs = [];
  const look = (budget) => {
    refs.length = 0;
    const top = scope();
    const lines = [];
    let used = 0;
    let hidden = 0;
    const add = (line) => {
      if (used + line.length > budget) { hidden += 1; return false; }
      used += line.length;
      lines.push(line);
      return true;
    };
    const visit = (el) => {
      if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SVG)$/i.test(el.tagName)) return;
      if (el.getAttribute("aria-hidden") === "true" || el.hasAttribute("inert")) return;
      const use = clickable(el);
      const field = isField(el);
      // File inputs and styled checkboxes are often invisible but still usable.
      const shown = visible(el) || (el.matches("input[type=checkbox],input[type=radio]") && el.labels?.length);
      if (use && shown && inScope(el, top)) {
        const info = describe(el);
        refs.push(el);
        const bits = [`[${refs.length}] ${info.role} "${info.name}"`];
        if (info.value) bits.push(`value "${info.value.slice(0, 80)}"`);
        if (info.secret) bits.push("password");
        if (info.checked !== undefined) bits.push(info.checked ? "checked" : "not checked");
        if (info.options) bits.push(`options: ${info.options.map((o) => `"${o}"`).join(", ").slice(0, 300)}`);
        if (info.disabled) bits.push("disabled");
        if (info.current) bits.push("current");
        if (info.expanded !== undefined) bits.push(info.expanded ? "open" : "closed");
        if (info.in && !/^section/.test(info.in)) bits.push(`in ${info.in}`);
        add(bits.join(", "));
      }
      if (!use && !field && /^H[1-6]$/.test(el.tagName) && visible(el) && inScope(el, top)) {
        add(`${"#".repeat(Number(el.tagName[1]))} ${clean(words(el)).slice(0, LIMIT)}`);
        for (const child of el.querySelectorAll(CONTROL)) visit(child);
        return;
      }
      // A label's words are already given with its field.
      if (el.tagName === "LABEL" && el.control) {
        if (el.contains(el.control)) visit(el.control);
        return;
      }
      for (const child of el.childNodes) {
        if (child.nodeType === Node.ELEMENT_NODE) visit(child);
        else if (!use && child.nodeType === Node.TEXT_NODE && el.tagName !== "OPTION"
            && clean(child.data) && !el.closest(CONTROL) && inScope(el, top) && visible(el)) {
          add(clean(child.data).slice(0, LIMIT));
        }
      }
    };
    visit(document.body);
    return { title: document.title, path: location.pathname + location.search, lines, hidden,
      dialog: top === document.body ? "" : (clean(top.getAttribute("aria-label")) || heading(top)) };
  };

  const squash = (text) => clean(text).toLowerCase().replace(/[^\p{L}\p{N}@.$€£%+-]+/gu, " ").trim();
  // Elements matching a saved step. More than one means the step is ambiguous.
  const find = (step, strict) => {
    look(1e9);
    const same = refs.map((el, i) => [el, i]).filter(([el]) => {
      const info = describe(el);
      return info.role === step.role && squash(info.name) === squash(step.name);
    });
    const exact = same.filter(([el]) => place(el) === (step.in || ""));
    const pick = strict || exact.length ? exact : same;
    return pick.map(([, i]) => i + 1);
  };

  // How long the document has been unchanged.
  let moved = performance.now();
  const watch = () => new MutationObserver(() => { moved = performance.now(); })
    .observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true });
  if (document.documentElement) watch(); else addEventListener("readystatechange", watch, { once: true });
  const quiet = () => document.readyState === "complete" ? performance.now() - moved : 0;

  window.__effectport = { describe, control, look, find, refs, quiet, value };

  // Recording. Only trusted events count, so page scripts cannot add steps.
  const report = (data) => window.__effectportStep && window.__effectportStep(data);
  const typed = new Map();
  const step = (el, what, extra) => report({
    do: what, ...describe(el), ...extra, page: location.pathname,
  });
  const flush = () => {
    for (const [el, text] of typed) {
      // `hide` lets the recorder blank the same text elsewhere. It is never saved.
      step(el, "fill", isSecret(el) ? { value: "", secret: true, hide: text } : { value: text });
    }
    typed.clear();
  };
  const isText = (el) => el.isContentEditable || el.tagName === "TEXTAREA"
    || (el.tagName === "INPUT" && !/^(checkbox|radio|submit|button|reset|file|image)$/.test(el.type));
  addEventListener("input", (event) => {
    const el = event.composedPath()[0];
    if (!event.isTrusted || !(el instanceof Element)) return;
    if (isText(el)) { isSecret(el); typed.delete(el); typed.set(el, value(el)); }
  }, true);
  addEventListener("change", (event) => {
    const el = event.composedPath()[0];
    if (!event.isTrusted || !(el instanceof Element)) return;
    if (el.tagName === "SELECT") { flush(); step(el, "select", { value: value(el) }); }
  }, true);
  addEventListener("click", (event) => {
    if (!event.isTrusted) return;
    const origin = event.composedPath()[0];
    const el = origin instanceof Element ? control(origin) : null;
    // A click on a label is followed by one on its control. Keep the second.
    if (!el || (el !== origin && origin.closest("label") && el.matches("input,select,textarea"))) return;
    // Enter in a form arrives as a click on its submit button. The key is the step.
    if (event.detail === 0 && performance.now() - entered < 50) return;
    flush();
    if (isText(el) || el.tagName === "SELECT") return;
    step(el, "click");
  }, true);
  let entered = -1000;
  addEventListener("keydown", (event) => {
    if (!event.isTrusted || !/^(Enter|Escape)$/.test(event.key)) return;
    const el = event.composedPath()[0];
    if (!(el instanceof Element) || el.tagName === "TEXTAREA") return;
    // Enter on a button or link arrives as a click, which is the clearer step.
    if (event.key === "Enter" && !isText(el)) return;
    flush();
    if (event.key === "Enter") entered = performance.now();
    step(control(el) || el, "press", { key: event.key });
  }, true);
  addEventListener("pagehide", flush, true);
  window.__effectport.flush = flush;
})();
