// Page helpers for screenshots.py, injected into every page before it loads.
// Home Assistant renders in nested shadow roots, so plain querySelector does not reach most elements.

window.__deep = (sel, root = document) => {
  const found = root.querySelector(sel);
  if (found) return found;
  for (const el of root.querySelectorAll("*")) {
    if (el.shadowRoot) {
      const f = window.__deep(sel, el.shadowRoot);
      if (f) return f;
    }
  }
  return null;
};

window.__deepAll = (sel, root = document, out = []) => {
  out.push(...root.querySelectorAll(sel));
  for (const el of root.querySelectorAll("*")) {
    if (el.shadowRoot) window.__deepAll(sel, el.shadowRoot, out);
  }
  return out;
};

window.__flowForm = () => {
  const step = window.__deep("step-flow-form");
  return step && step.shadowRoot && step.shadowRoot.querySelector("ha-form");
};

// fill the whole config flow form at once, like a user would
window.__fillForm = (data) => {
  const form = window.__flowForm();
  const value = { ...(form.data || {}), ...data };
  form.dispatchEvent(new CustomEvent("value-changed", { detail: { value }, bubbles: true, composed: true }));
};

// stretch a card (and every element between it and the grid item) to the height of its grid row
const stretch = (item) => {
  let node = window.__deep("ha-card", item.shadowRoot || item) || window.__deep("ha-card", item);
  if (node) node.style.boxSizing = "border-box";
  while (node && node !== item) {
    const root = node.getRootNode(); // a style sheet also survives cards that re-render their shadow root
    if (root instanceof ShadowRoot && !root.__equalHeight) {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(":host{display:block;height:100%} ha-card{height:100%;box-sizing:border-box}");
      root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
      root.__equalHeight = true;
    }
    if (node.style) {
      node.style.height = "100%";
      if (node.tagName !== "HA-CARD" && getComputedStyle(node).display === "inline") node.style.display = "block";
    }
    node = node.parentNode || node.host;
    if (node instanceof ShadowRoot) node = node.host;
  }
};

// the single card of the panel view: fixed width, margin in the page colour, equal card heights per row
window.__prepareShot = (width, margin, gap) => {
  const html = document.documentElement.style;
  for (const v of ["--grid-card-gap", "--vertical-stack-card-gap", "--horizontal-stack-card-gap"]) {
    html.setProperty(v, `${gap}px`);
  }
  const view = window.__deep("hui-panel-view");
  const el = view.shadowRoot.querySelector("hui-card") || view.shadowRoot.firstElementChild;
  const bg = getComputedStyle(view).getPropertyValue("--primary-background-color").trim() || "#fafafa";
  el.style.cssText += `;display:block;box-sizing:border-box;width:${width}px;padding:${margin}px;background:${bg};`;
  const grid =
    window.__deep("hui-grid-card", el.shadowRoot || el) ||
    (el.tagName === "HUI-GRID-CARD" ? el : null) ||
    [...el.querySelectorAll("*")].find((e) => e.tagName === "HUI-GRID-CARD");
  const gridRoot = grid && grid.shadowRoot && grid.shadowRoot.querySelector("#root");
  if (gridRoot) {
    for (const item of gridRoot.children) {
      item.style.height = "100%";
      const stack = window.__deep("hui-vertical-stack-card", item) || window.__deep("hui-horizontal-stack-card", item);
      if (!stack) stretch(item);
    }
  }
  return el;
};

// plain page colour behind the open dialog; returns the area to capture (dialog plus margin)
window.__prepareDialog = (margin) => {
  const app = document.querySelector("home-assistant");
  const main = app.shadowRoot.querySelector("home-assistant-main");
  if (main) main.style.display = "none";
  const html = document.documentElement.style;
  for (const v of ["--wa-color-overlay-modal", "--mdc-dialog-scrim-color"]) html.setProperty(v, "transparent");
  html.setProperty("--ha-dialog-scrim-backdrop-filter", "none");
  let active = document.activeElement; // no focus ring or focused field
  while (active && active.shadowRoot && active.shadowRoot.activeElement) active = active.shadowRoot.activeElement;
  if (active && active.blur) active.blur();
  const boxes = window.__deepAll("dialog[open]").map((e) => e.getBoundingClientRect()).filter((r) => r.width > 200);
  const r = boxes[boxes.length - 1];
  return { x: r.x - margin, y: r.y - margin, width: r.width + 2 * margin, height: r.height + 2 * margin };
};

// a whole frontend page at the window width; optional selector = only that element. Returns the area to capture.
window.__preparePage = (width, selector, maxHeight) => {
  let active = document.activeElement;
  while (active && active.shadowRoot && active.shadowRoot.activeElement) active = active.shadowRoot.activeElement;
  if (active && active.blur) active.blur();
  if (selector) {
    const r = window.__deep(selector).getBoundingClientRect();
    return { x: r.x, y: r.y, width: r.width, height: Math.min(r.height, maxHeight) };
  }
  // up to the bottom of the last card on the page plus the usual margin, so there is no empty space below
  const bottoms = window.__deepAll("ha-card").map((e) => e.getBoundingClientRect()).filter((r) => r.height > 0).map((r) => r.bottom);
  const bottom = bottoms.length ? Math.max(...bottoms) + 32 : document.documentElement.scrollHeight;
  return { x: 0, y: 0, width, height: Math.min(bottom, maxHeight) };
};

// in edit mode: open the visual editor of the first card (returns false until the edit button exists)
window.__openCardEditor = () => {
  if (window.__deep("hui-dialog-edit-card")) return true;
  const options = window.__deep("hui-card-options");
  const wrapper = window.__deep("hui-card-edit-mode");
  const target = options || wrapper;
  if (!target) return false;
  const root = target.shadowRoot || target;
  const button = [...root.querySelectorAll("ha-button, mwc-button, ha-icon-button, .edit-overlay, [role=button]")][0];
  (button || target).click();
  return false;
};
