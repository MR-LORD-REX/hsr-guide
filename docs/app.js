"use strict";

const archive = { characters: [], tier_lists: [], limit: 20, ready: false };
const find = (selector) => document.querySelector(selector);
const escapeHTML = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
const elementColors = { Fire: "#a84f3f66", Ice: "#5184a566", Imaginary: "#a38c4966", Lightning: "#85539866", Physical: "#8b8d9666", Quantum: "#56539266", Wind: "#488d7e66" };
const pathIcons = { Destruction: "warrior.webp", "The Hunt": "rogue.webp", Hunt: "rogue.webp", Erudition: "mage.webp", Harmony: "shaman.webp", Nihility: "warlock.webp", Preservation: "knight.webp", Abundance: "priest.webp", Remembrance: "memory.webp", Elation: "elation.webp" };
let toastTimeout;

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Source date unavailable" : new Intl.DateTimeFormat("en", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(date);
}

function showToast(message) {
  clearTimeout(toastTimeout);
  find("#toast").textContent = message;
  find("#toast").hidden = false;
  toastTimeout = setTimeout(() => { find("#toast").hidden = true; }, 2500);
}

function bindImageFallbacks(container) {
  container.querySelectorAll("img").forEach((image) => {
    image.addEventListener("error", () => { image.hidden = true; }, { once: true });
  });
}

function populateFilters() {
  for (const key of ["element", "path"]) {
    const values = [...new Set(archive.characters.map((character) => character[key]).filter(Boolean))].sort();
    for (const value of values) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      find("#" + key).append(option);
    }
  }
}

function renderCharacters() {
  const query = find("#search").value.trim().toLocaleLowerCase();
  const element = find("#element").value;
  const path = find("#path").value;
  const rarity = find("#rarity").value;
  const matches = archive.characters.filter((character) => character.name.toLocaleLowerCase().includes(query)
    && (!element || character.element === element) && (!path || character.path === path)
    && (!rarity || String(character.rarity) === rarity));
  find("#result-count").textContent = matches.length + " / " + archive.characters.length + " records";
  find("#empty-state").hidden = matches.length > 0;
  find("#load-more").hidden = matches.length <= archive.limit;
  const grid = find("#character-grid");
  grid.innerHTML = matches.slice(0, archive.limit).map((character) => {
    const record = String(archive.characters.indexOf(character) + 1).padStart(3, "0");
    const name = escapeHTML(character.name);
    const pathIcon = pathIcons[character.path];
    const elementIcon = elementColors[character.element] ? '<img class="character-element" src="assets/elements/' + character.element.toLowerCase() + '.png" alt="">' : "";
    return '<a class="character-card" data-rarity="' + Number(character.rarity || 0) + '" href="' + escapeHTML(character.page) + '" data-slug="' + escapeHTML(character.slug) + '" aria-label="View ' + name + ' build guide" style="--element-glow:' + (elementColors[character.element] || "#78709b55") + '">'
      + '<div class="character-visual"><span class="record-number">NO. ' + record + '</span>'
      + (character.portrait ? '<img class="character-portrait" src="' + escapeHTML(character.portrait) + '" loading="lazy" decoding="async" alt="' + name + '">' : "")
      + elementIcon + '<span class="character-rarity" aria-label="' + Number(character.rarity || 0) + ' stars">' + "★".repeat(Math.min(5, Math.max(0, character.rarity || 0))) + '</span></div>'
      + '<div class="character-info"><h3>' + name + '</h3><span class="card-arrow" aria-hidden="true">↗</span><p>'
      + (pathIcon ? '<img class="character-path" src="assets/paths/' + pathIcon + '" alt="">' : "")
      + escapeHTML(character.path || "Unknown path") + ' <span>·</span> ' + escapeHTML(character.element || "Unknown") + '</p></div></a>';
  }).join("");
  grid.setAttribute("aria-busy", "false");
  bindImageFallbacks(grid);
  grid.querySelectorAll(".character-card").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      location.hash = "builds/" + encodeURIComponent(link.dataset.slug);
    });
  });
}

function clearFilters() {
  for (const id of ["search", "element", "path", "rarity"]) find("#" + id).value = "";
  archive.limit = 20;
  renderCharacters();
}

function openGuide(character, kind = "guide") {
  const dialog = find("#card-dialog");
  const cards = character.cards || { guide: { image: character.image, width: character.width, height: character.height } };
  const card = cards[kind] || cards.guide;
  kind = cards[kind] ? kind : "guide";
  find("#dialog-card-kind").textContent = { guide: "CONCISE GUIDE / 01", analytics: "ANALYTICS / 02", teams: "TEAMS / 03" }[kind];
  find("#dialog-card-status").textContent = { guide: "Guide card 01 / 03", analytics: "Analytics card 02 / 03", teams: "Teams card 03 / 03" }[kind];
  const tabs = find("#dialog-card-tabs");
  tabs.innerHTML = ["guide", "analytics", "teams"].filter((key) => cards[key]).map((key) => '<button type="button" class="mode-tab" aria-pressed="' + (key === kind) + '" data-card="' + key + '">' + { guide: "Concise guide", analytics: "Analytics", teams: "Teams" }[key] + '</button>').join("");
  tabs.querySelectorAll("button").forEach((button) => button.addEventListener("click", () => openGuide(character, button.dataset.card)));
  find("#dialog-title").textContent = character.name;
  const image = find("#dialog-image");
  image.src = card.image;
  image.alt = character.name + { guide: " concise build guide", analytics: " usage analytics", teams: " endgame teams" }[kind];
  image.width = card.width;
  image.height = card.height;
  const download = find("#dialog-download");
  download.href = card.image;
  download.download = character.slug + "-" + kind + ".png";
  find("#dialog-source").href = character.source;
  find("#dialog-page").href = character.page;
  if (!dialog.open) dialog.showModal();
}

function renderTier(mode) {
  const tier = archive.tier_lists.find((entry) => entry.mode === mode.toUpperCase()) || archive.tier_lists[0];
  if (!tier) {
    find("#tier-title").textContent = "Tier lists are not available yet.";
    return;
  }
  find("#mode-tabs").innerHTML = archive.tier_lists.map((entry) => '<button class="mode-tab" type="button" aria-pressed="' + (entry.mode === tier.mode) + '" data-mode="' + entry.mode + '">' + escapeHTML(entry.name) + '</button>').join("");
  find("#mode-tabs").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => { location.hash = "tier-lists/" + button.dataset.mode.toLowerCase(); });
  });
  find("#tier-title").textContent = tier.name;
  find("#tier-updated").textContent = "Rendered " + formatDate(tier.updated_at) + (tier.source_updated ? " · Source: " + tier.source_updated : "");
  const image = find("#tier-image");
  image.src = tier.image;
  image.alt = tier.name + " character tier list";
  image.width = tier.width;
  image.height = tier.height;
  find("#tier-link").href = tier.page;
  find("#tier-link").hidden = false;
  find("#tier-download").href = tier.image;
  find("#tier-download").download = tier.mode.toLowerCase() + "-tierlist.png";
  find("#tier-download").hidden = false;
  find("#tier-source").href = tier.source;
}

function route() {
  const [requested, selected = ""] = location.hash.slice(1).split("/");
  const view = ["builds", "tier-lists", "library"].includes(requested) ? requested : "builds";
  if (requested === "roster") return;
  document.querySelectorAll(".view").forEach((section) => { section.hidden = section.id !== "view-" + view; });
  document.querySelectorAll(".nav-link").forEach((link) => {
    const active = link.dataset.view === view;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");
  });
  if (!archive.ready) return;
  if (view === "tier-lists") renderTier(selected);
  const character = view === "builds" && archive.characters.find((entry) => encodeURIComponent(entry.slug) === selected);
  if (character) openGuide(character);
  else if (find("#card-dialog").open) find("#card-dialog").close();
  document.title = (character ? character.name + " build" : { builds: "Star Rail build archive", "tier-lists": "Star Rail tier lists", library: "Python library" }[view]) + " · HSR Guide";
}

for (const selector of ["#search", "#element", "#path", "#rarity"]) {
  find(selector).addEventListener(selector === "#search" ? "input" : "change", () => { archive.limit = 20; renderCharacters(); });
}
find("#reset-filters").addEventListener("click", clearFilters);
find("#clear-search").addEventListener("click", clearFilters);
find("#load-more").addEventListener("click", () => { archive.limit += 20; renderCharacters(); });
find("#dialog-close").addEventListener("click", () => { find("#card-dialog").close(); });
find("#card-dialog").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) {
    const bounds = event.currentTarget.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) event.currentTarget.close();
  }
});
find("#card-dialog").addEventListener("close", () => {
  if (location.hash.startsWith("#builds/")) history.replaceState(null, "", "#builds");
  document.title = "Star Rail build archive · HSR Guide";
});
find("#dialog-image").addEventListener("error", () => { showToast("The card image could not load. Try the character page."); });
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName) && !find("#card-dialog").open) {
    event.preventDefault();
    location.hash = "builds";
    find("#search").focus();
  }
});
document.querySelectorAll(".copy-button").forEach((button) => {
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(document.getElementById(button.dataset.copy).textContent);
      showToast("Copied to clipboard");
    } catch {
      showToast("Select the code and copy it manually.");
    }
  });
});
window.addEventListener("hashchange", route);
route();

async function initialize() {
  try {
    const response = await fetch("catalog.json");
    if (!response.ok) throw new Error("Catalog request failed: " + response.status);
    const catalog = await response.json();
    if (!Array.isArray(catalog.characters) || !Array.isArray(catalog.tier_lists)) throw new Error("Invalid catalog");
    Object.assign(archive, catalog, { ready: true });
    find("#character-count").textContent = archive.characters.length;
    find("#tier-count").textContent = archive.tier_lists.length;
    find("#last-sync").textContent = formatDate(catalog.updated_at) + " UTC";
    populateFilters();
    renderCharacters();
    const featured = archive.characters.find((character) => character.slug === "acheron") || archive.characters[0];
    if (featured?.splash) {
      const art = find("#hero-art");
      art.addEventListener("load", () => { art.hidden = false; });
      art.src = featured.splash;
      find("#hero-caption strong").textContent = featured.name;
      find("#hero-caption").hidden = false;
    }
    route();
  } catch (error) {
    console.error(error);
    find("#catalog-error").textContent = "The archive could not load. Please refresh, or run the site builder and serve its staged output over HTTP.";
    find("#catalog-error").hidden = false;
    find("#result-count").textContent = "Archive unavailable";
    find("#character-grid").setAttribute("aria-busy", "false");
  }
}
initialize();
