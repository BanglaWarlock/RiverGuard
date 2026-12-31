// Hash router: #/overview, #/map ... Each view is { mount(root), show?() , hide?() }.
const views = {};
let current = null;

export function register(name, view, root) {
  views[name] = { view, root, mounted: false };
}

export function navigate(name) {
  if (!views[name]) name = Object.keys(views)[0];
  if (location.hash !== "#/" + name) { location.hash = "#/" + name; return; }   // hashchange calls render()
  render();
}

function render() {
  const name = location.hash.replace(/^#\//, "");
  const target = views[name] ? name : Object.keys(views)[0];
  Object.entries(views).forEach(([n, v]) => {
    const active = n === target;
    v.root.hidden = !active;
    if (active) {
      if (!v.mounted) { v.view.mount(v.root); v.mounted = true; }
      v.view.show?.();
    } else if (n === current) v.view.hide?.();
  });
  current = target;
  document.querySelectorAll("[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === target));
}

export const currentView = () => current;
export function start() {
  window.addEventListener("hashchange", render);
  render();
}
