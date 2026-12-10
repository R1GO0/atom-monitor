import { csvWithImages, csvWorkbook, excelWorkbook, fetchExportImages } from "./export.js?v=export-images-1";

const SOURCE_GROUPS = {
  builders: "Строительство и монтаж",
  china: "Операторы и подрядчики Китая",
  regulators: "Регуляторы и операторы АЭС",
  industry: "Отраслевые издания",
  science: "Наука и технологии",
  companies: "Атомные компании",
};

const SOURCE_STATUS = {
  pending: "ожидает сбора", unavailable: "сбор недоступен", cached: "сохранённые новости",
  verified: "подтверждено по публикациям", empty: "нет свежих материалов",
};
const LEGACY_TOPICS = {
  construction: "Строительство", reactors: "Реакторы и эксплуатация", safety: "Безопасность и регулирование",
  fuel: "Топливный цикл", economy: "Рынки и экономика", international: "Другие новости отрасли",
};
const state = {
  articles: [], sources: [], tracker: [], topics: LEGACY_TOPICS, stages: {}, companies: {}, regions: {},
  language: "all", region: "all", query: "", loaded: false, failed: false,
};
const themeToggle = document.querySelector("#theme-toggle");
const filterPanel = document.querySelector(".filters");
const filterToggle = document.querySelector("#filter-toggle");
const filterControls = document.querySelector("#filter-controls");
const backToTop = document.querySelector("#back-to-top");
const elements = {
  search: document.querySelector("#search-input"),
  source: document.querySelector("#source-filter"),
  company: document.querySelector("#company-filter"),
  topic: document.querySelector("#topic-filter"),
  date: document.querySelector("#date-filter"),
  feed: document.querySelector("#feed-list"),
  empty: document.querySelector("#empty-state"),
  emptyMessage: document.querySelector("#empty-message"),
  results: document.querySelector("#result-count"),
  total: document.querySelector("#total-count"),
  sourceCount: document.querySelector("#source-count"),
  updated: document.querySelector("#updated-at"),
  sources: document.querySelector("#source-list"),
  export: document.querySelector("#export-button"),
  exportCsv: document.querySelector("#export-csv"),
  exportZip: document.querySelector("#export-zip"),
  exportCount: document.querySelector("#export-count"),
  exportStatus: document.querySelector("#export-status"),
  regionTabs: document.querySelector("#region-tabs"),
  trackerCountry: document.querySelector("#tracker-country"),
  trackerReactor: document.querySelector("#tracker-reactor"),
  trackerStage: document.querySelector("#tracker-stage"),
  trackerList: document.querySelector("#tracker-list"),
  trackerScroll: document.querySelector(".tracker-scroll"),
  trackerStatus: document.querySelector("#tracker-status"),
};
let exporting = false;

function safeUrl(value) {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

function applyTheme(theme, persist = false) {
  const isDark = theme === "dark";
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
  themeToggle.setAttribute("aria-pressed", String(isDark));
  themeToggle.setAttribute("aria-label", isDark ? "Включить светлую тему" : "Включить тёмную тему");
  themeToggle.title = isDark ? "Включить светлую тему" : "Включить тёмную тему";
  document.querySelector('meta[name="theme-color"]').content = isDark ? "#0e1510" : "#f3f5f1";
  if (persist) {
    try { localStorage.setItem("atom-monitor-theme", isDark ? "dark" : "light"); } catch { /* Storage may be disabled. */ }
  }
}

let savedTheme = "light";
try { savedTheme = localStorage.getItem("atom-monitor-theme") || "light"; } catch { /* Use the light theme when storage is unavailable. */ }
applyTheme(savedTheme === "dark" ? "dark" : "light");
themeToggle.addEventListener("click", () => {
  applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true);
});

const heroArt = document.querySelector(".hero-art");
if (window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
  window.addEventListener("pointermove", (event) => {
    const x = (event.clientX / window.innerWidth - 0.5) * 96;
    const y = (event.clientY / window.innerHeight - 0.5) * 64;
    heroArt.style.setProperty("--pointer-x", `${x.toFixed(1)}px`);
    heroArt.style.setProperty("--pointer-y", `${y.toFixed(1)}px`);
  }, { passive: true });
  window.addEventListener("pointerleave", () => {
    heroArt.style.setProperty("--pointer-x", "0px");
    heroArt.style.setProperty("--pointer-y", "0px");
  }, { passive: true });
}

function setFilterPanelCollapsed(collapsed) {
  filterPanel.classList.toggle("is-collapsed", collapsed);
  filterControls.hidden = collapsed;
  filterToggle.setAttribute("aria-expanded", String(!collapsed));
  filterToggle.textContent = collapsed ? "Показать" : "Свернуть";
}

const mobileFilterQuery = window.matchMedia("(max-width: 800px)");
if (mobileFilterQuery.matches) setFilterPanelCollapsed(true);
filterToggle.addEventListener("click", () => {
  setFilterPanelCollapsed(filterToggle.getAttribute("aria-expanded") === "true");
});
mobileFilterQuery.addEventListener("change", (event) => {
  setFilterPanelCollapsed(event.matches);
});

function updateBackToTop() {
  backToTop.hidden = window.scrollY < 480;
}
window.addEventListener("scroll", updateBackToTop, { passive: true });
window.addEventListener("hashchange", updateBackToTop, { passive: true });
window.addEventListener("pageshow", updateBackToTop, { passive: true });
window.addEventListener("load", updateBackToTop, { once: true });
requestAnimationFrame(() => requestAnimationFrame(updateBackToTop));
backToTop.addEventListener("click", () => {
  const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  window.scrollTo({ top: 0, behavior });
});
updateBackToTop();

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Дата не указана";
  return new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", year: "numeric" }).format(date).replace(" г.", "");
}

function formatUpdated(value) {
  if (!value) return "нет данных";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "нет данных";
  return new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(date);
}

function makeNode(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function fillSources() {
  elements.source.replaceChildren(new Option("Все источники", "all"));
  elements.sources.replaceChildren();
  const groups = new Map();
  state.sources.forEach((source) => {
    if (!source?.id || !source?.name) return;
    const count = Number(source.article_count) || 0;
    const status = SOURCE_STATUS[source.status] || "";
    const group = SOURCE_GROUPS[source.group] || "Источники";
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push({ ...source, count, status });
  });
  if (!groups.size) {
    elements.sources.append(makeNode("span", "source-placeholder", "Источники появятся после первого обновления"));
    return;
  }
  groups.forEach((sources, label) => {
    const optgroup = makeNode("optgroup");
    optgroup.label = label;
    const group = makeNode("div", "source-group");
    group.append(makeNode("strong", "", label));
    sources.forEach((source) => {
      const option = new Option(`${source.name} · ${source.count}`, source.id);
      optgroup.append(option);
      const href = safeUrl(source.site);
      const node = makeNode(href ? "a" : "span", `source-name${source.count ? "" : " source-name-idle"}`,
        `${source.name} · ${source.count}${source.status ? " · " + source.status : ""}`);
      if (href) {
        node.href = href;
        node.target = "_blank";
        node.rel = "noopener noreferrer";
      }
      if (source.error) node.title = source.error;
      group.append(node);
    });
    elements.source.add(optgroup);
    elements.sources.append(group);
  });
}

function addOptions(select, pairs) {
  for (const [value, label] of pairs) select.add(new Option(label, value));
}

function setupFilters() {
  addOptions(elements.topic, Object.entries(state.topics));
  addOptions(elements.company, Object.entries(state.companies));
  for (const [key, name] of Object.entries(state.regions)) {
    const button = makeNode("button", "", name);
    button.type = "button";
    button.dataset.region = key;
    button.setAttribute("aria-pressed", "false");
    elements.regionTabs.append(button);
  }
  elements.regionTabs.hidden = !Object.keys(state.regions).length;
  const params = new URLSearchParams(location.search);
  const company = params.get("company");
  if (Object.hasOwn(state.companies, company)) elements.company.value = company;
  const region = params.get("region");
  if (Object.hasOwn(state.regions, region)) setRegion(region);

  const countries = [...new Set(state.tracker.map((row) => row.country))].sort((a, b) => a.localeCompare(b, "ru"));
  const reactors = [...new Set(state.tracker.map((row) => row.reactor).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ru"));
  addOptions(elements.trackerCountry, countries.map((value) => [value, value]));
  addOptions(elements.trackerReactor, reactors.map((value) => [value, value]));
  addOptions(elements.trackerStage, Object.entries(state.stages));
}

function setRegion(region) {
  state.region = region;
  for (const button of elements.regionTabs.querySelectorAll("button")) {
    const active = button.dataset.region === region;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }
}

function updateFilterUrl() {
  const url = new URL(location.href);
  for (const [key, value] of Object.entries({ company: elements.company.value, region: state.region })) {
    if (value === "all") url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  }
  history.replaceState(null, "", url);
}

function filteredArticles() {
  const source = elements.source.value;
  const company = elements.company.value;
  const topic = elements.topic.value;
  const days = elements.date.value === "all" ? null : Number(elements.date.value);
  const cutoff = days ? Date.now() - days * 24 * 60 * 60 * 1000 : null;
  const query = state.query.trim().toLocaleLowerCase("ru");

  return state.articles.filter((article) => {
    if (source !== "all" && article.source_id !== source) return false;
    if (topic !== "all" && article.topic !== topic) return false;
    if (company !== "all" && !article.companies?.includes(company)) return false;
    if (state.region !== "all" && !article.regions?.includes(state.region)) return false;
    if (state.language !== "all" && article.language !== state.language) return false;
    const published = new Date(article.published_at).getTime();
    if (cutoff && (!Number.isFinite(published) || published < cutoff)) return false;
    if (query) {
      const companyNames = (article.companies || []).map((id) => state.companies[id]);
      const searchText = [article.title, article.summary, article.source, article.project, article.reactor,
        ...(article.countries || []), ...companyNames].join(" ").toLocaleLowerCase("ru");
      if (!query.split(/\s+/).every((part) => searchText.includes(part))) return false;
    }
    return true;
  }).sort((a, b) => Number(a.priority === "low") - Number(b.priority === "low")
    || new Date(b.published_at) - new Date(a.published_at));
}

function topicLabel(topic) {
  return state.topics[topic] || "Другие новости отрасли";
}

function newsImagePath(article) {
  const path = article.image_path || "";
  return /^data\/images\/[a-f0-9]{24}\.webp$/.test(path) ? path : "";
}

function renderArticle(article, index) {
  const card = makeNode("article", "news-card");
  card.style.animationDelay = `${Math.min(index, 7) * 35}ms`;
  const body = makeNode("div", "card-body");
  const imagePath = newsImagePath(article);
  if (imagePath) {
    const preview = makeNode("a", "news-image");
    preview.href = imagePath;
    preview.target = "_blank";
    preview.rel = "noopener";
    preview.setAttribute("aria-label", `Открыть изображение к новости «${article.title || "Без заголовка"}»`);
    const image = makeNode("img");
    image.alt = "";
    image.loading = "lazy";
    image.decoding = "async";
    image.addEventListener("error", () => preview.remove(), { once: true });
    image.src = imagePath;
    preview.append(image);
    body.append(preview);
  }
  const content = makeNode("div", "card-content");
  body.append(content);
  const topline = makeNode("div", "card-topline");
  topline.append(makeNode("span", "topic-chip", topicLabel(article.topic)));
  topline.append(makeNode("span", "language-chip", (article.language || "ru").toUpperCase()));
  if (article.primary) topline.append(makeNode("span", "language-chip", "Первоисточник"));
  if (article.priority === "low") topline.append(makeNode("span", "language-chip", "Мало подробностей"));
  content.append(topline);

  const href = safeUrl(article.url);
  const title = makeNode("a", "news-title", article.title || "Материал без заголовка");
  if (href) {
    title.href = href;
    title.target = "_blank";
    title.rel = "noopener noreferrer";
  } else {
    title.removeAttribute("href");
    title.setAttribute("aria-disabled", "true");
  }
  content.append(title);

  if (article.language) title.lang = article.language;
  if (article.summary) {
    const summary = makeNode("p", "news-summary", article.summary);
    if (article.language) summary.lang = article.language;
    content.append(summary);
  }
  const facts = [article.project && [article.project, article.unit && `блок № ${article.unit}`].filter(Boolean).join(", "),
    article.reactor, ...(article.technical || []), ...(article.costs || [])].filter(Boolean);
  if (facts.length) content.append(makeNode("p", "news-facts", [...new Set(facts)].slice(0, 5).join(" · ")));
  if (href) {
    const links = makeNode("div", "card-links");
    const original = makeNode("a", "original-link");
    original.href = href;
    original.target = "_blank";
    original.rel = "noopener noreferrer";
    original.append(makeNode("span", "", "↗"), document.createTextNode("Читать оригинал"));
    const report = makeNode("a", "text-button report-link", "Это не по теме");
    const issue = new URL("https://github.com/R1GO0/atom-monitor/issues/new");
    issue.searchParams.set("title", "Модерация ленты · " + (article.title || "").slice(0, 120));
    issue.searchParams.set("body", `Материал: ${href}\n\nПричина (например, найм, соцпроект, нерелевантный анонс):\n`);
    report.href = issue.href;
    report.target = "_blank";
    report.rel = "noopener noreferrer";
    report.title = "Открыть черновик замечания в GitHub";
    links.append(original, report);
    content.append(links);
  }

  const source = makeNode("div", "card-source");
  source.append(makeNode("strong", "", article.source || "Источник"));
  const time = makeNode("time", "", formatDate(article.published_at));
  time.dateTime = article.published_at || "";
  source.append(time);
  card.append(body, source);
  return card;
}

function render() {
  if (!state.loaded) return;
  const articles = filteredArticles();
  elements.feed.replaceChildren();
  elements.feed.setAttribute("aria-busy", "false");
  elements.results.textContent = `${articles.length} ${pluralize(articles.length, "материал", "материала", "материалов")}`;
  elements.exportCount.textContent = String(articles.length);
  updateExportControls(articles);
  elements.empty.hidden = articles.length > 0;
  elements.feed.hidden = articles.length === 0;

  if (!articles.length) {
    elements.emptyMessage.textContent = state.failed
      ? "Не удалось загрузить файл ленты. Откройте сайт через веб-сервер."
      : state.articles.length
      ? "По этому запросу ничего не нашлось. Измените условия или очистите фильтры."
      : "Лента наполнится после первого успешного сбора материалов из открытых источников.";
    return;
  }
  articles.forEach((article, index) => elements.feed.append(renderArticle(article, index)));
}

function renderTracker() {
  const country = elements.trackerCountry.value;
  const reactor = elements.trackerReactor.value;
  const stage = elements.trackerStage.value;
  const rows = [];
  for (const row of state.tracker) {
    if (country !== "all" && row.country !== country) continue;
    if (reactor !== "all" && row.reactor !== reactor) continue;
    const event = row.events.find((item) => stage === "all" || item.stage === stage);
    if (event) rows.push({ row, event });
  }
  rows.sort((a, b) => new Date(b.event.published_at) - new Date(a.event.published_at));
  elements.trackerList.replaceChildren();
  for (const { row, event } of rows) {
    const item = makeNode("tr");
    const name = makeNode("th", "", `${row.project}, блок № ${row.unit}`);
    name.scope = "row";
    item.append(name, makeNode("td", "", row.country), makeNode("td", "", row.reactor || "—"),
      makeNode("td", "", state.stages[event.stage] || event.stage));
    const evidence = makeNode("td");
    const href = safeUrl(event.url);
    const label = `${formatDate(event.published_at)} · ${event.source}`;
    const link = makeNode(href ? "a" : "span", "", label);
    if (href) {
      link.href = href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.title = event.title;
    }
    evidence.append(link);
    item.append(evidence);
    elements.trackerList.append(item);
  }
  elements.trackerScroll.hidden = rows.length === 0;
  elements.trackerStatus.textContent = rows.length
    ? `${rows.length} ${pluralize(rows.length, "энергоблок", "энергоблока", "энергоблоков")}`
    : state.failed ? "Не удалось загрузить данные трекера." : "По этим условиям пока нет подтверждённых вех.";
}

function pluralize(count, one, few, many) {
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

function resetFilters() {
  elements.search.value = "";
  elements.source.value = "all";
  elements.company.value = "all";
  elements.topic.value = "all";
  elements.date.value = "all";
  state.query = "";
  state.language = "all";
  setRegion("all");
  updateFilterUrl();
  document.querySelectorAll(".segment").forEach((button) => {
    const active = button.dataset.language === "all";
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  render();
}

function updateExportControls(articles) {
  elements.export.disabled = exporting || articles.length === 0;
  elements.exportCsv.disabled = elements.export.disabled;
  elements.exportZip.disabled = exporting || !articles.some(newsImagePath);
}

async function downloadExport(format) {
  const articles = filteredArticles();
  if (!articles.length || exporting) return;
  exporting = true;
  updateExportControls(articles);
  elements.exportStatus.textContent = "";
  const rows = [["Заголовок", "Дата публикации (UTC)", "Источник", "Тема", "Язык", "Регион", "Страна",
    "Проект", "Блок", "Тип реактора", "Веха в новости", "Технические параметры",
    "Стоимость", "Упомянутые сроки", "Описание", "Ссылка", "Компании", "Первоисточник", "Автор"]];
  articles.forEach((article) => rows.push([
    article.title || "",
    article.published_at || "",
    article.source || "",
    topicLabel(article.topic),
    article.language || "",
    (article.regions || []).map((id) => state.regions[id]).join(", "),
    (article.countries || []).join(", "),
    article.project || "",
    Number(article.unit) || "",
    article.reactor || "",
    state.stages[article.stage] || "",
    (article.technical || []).join(" · "),
    (article.costs || []).join(" · "),
    (article.deadlines || []).join(" · "),
    article.summary || "",
    article.url || "",
    (article.companies || []).map((id) => state.companies[id]).join(", "),
    article.primary ? "Да" : "",
    article.author || "",
  ]));
  const paths = articles.map(newsImagePath);
  const excel = format === "xlsx";
  const archive = format === "zip";
  if (excel) rows[0].push("Изображение");
  rows[0].push("Ссылка на изображение");
  if (archive) rows[0].push("Файл изображения");

  try {
    if ((excel || archive) && paths.some(Boolean)) elements.exportStatus.textContent = "Загружаем картинки для выгрузки…";
    const images = excel || archive ? await fetchExportImages(paths, excel) : new Map();
    const pictures = new Map();
    const links = new Map();
    let missing = 0;
    paths.forEach((path, index) => {
      const row = index + 1;
      const image = images.get(path);
      const link = path ? new URL(path, location.href).href : "";
      if (excel) rows[row].push("");
      rows[row].push(link);
      if (archive) rows[row].push(image ? path.slice("data/".length) : "");
      if (excel && link) links.set(row, link);
      if (excel && image) pictures.set(row, image);
      if ((excel || archive) && path && !image) missing += 1;
    });

    const files = archive ? new Map([...images].map(([path, bytes]) => [path.slice("data/".length), bytes])) : null;
    const blob = excel ? excelWorkbook(rows, pictures, links) : archive ? csvWithImages(rows, files) : csvWorkbook(rows);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `atom-monitor-${new Date().toISOString().slice(0, 10)}.${format}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    elements.exportStatus.textContent = missing ? `Часть картинок не загрузилась (${missing}). Ссылки есть в таблице.` : "";
  } catch (error) {
    elements.exportStatus.textContent = "Не удалось подготовить файл. Попробуйте ещё раз.";
    console.error("Ошибка выгрузки:", error);
  } finally {
    exporting = false;
    updateExportControls(filteredArticles());
  }
}

async function loadFeed() {
  try {
    const response = await fetch("data/news.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`Ошибка загрузки: ${response.status}`);
    const payload = await response.json();
    state.articles = Array.isArray(payload.articles) ? payload.articles : [];
    state.sources = Array.isArray(payload.sources) ? payload.sources : [];
    state.tracker = Array.isArray(payload.tracker) ? payload.tracker : [];
    state.topics = payload.topics || LEGACY_TOPICS;
    state.stages = payload.stages || {};
    state.regions = payload.regions || {};
    state.companies = payload.companies || {};
    fillSources();
    setupFilters();
    elements.total.textContent = new Intl.NumberFormat("ru-RU").format(state.articles.length);
    const activeSources = state.sources.filter((source) => Number(source.article_count) > 0).length;
    elements.sourceCount.textContent = new Intl.NumberFormat("ru-RU").format(activeSources);
    elements.updated.textContent = formatUpdated(payload.generated_at);
    state.loaded = true;
    render();
    renderTracker();
  } catch (error) {
    state.sources = [];
    fillSources();
    elements.total.textContent = "0";
    elements.sourceCount.textContent = "0";
    elements.updated.textContent = "нет данных";
    state.loaded = true;
    state.failed = true;
    render();
    renderTracker();
    console.error("Не удалось загрузить ленту новостей:", error);
  }
}

elements.search.addEventListener("input", (event) => { state.query = event.target.value; render(); });
[elements.source, elements.topic, elements.date].forEach((select) => select.addEventListener("change", render));
elements.company.addEventListener("change", () => { updateFilterUrl(); render(); });
elements.regionTabs.addEventListener("click", (event) => {
  const region = event.target.closest("button")?.dataset.region;
  if (!region) return;
  setRegion(region);
  updateFilterUrl();
  render();
});
[elements.trackerCountry, elements.trackerReactor, elements.trackerStage]
  .forEach((select) => select.addEventListener("change", renderTracker));
document.querySelectorAll(".segment").forEach((button) => button.addEventListener("click", () => {
  state.language = button.dataset.language;
  document.querySelectorAll(".segment").forEach((item) => {
    const active = item === button;
    item.classList.toggle("active", active);
    item.setAttribute("aria-pressed", String(active));
  });
  render();
}));
document.querySelector("#reset-filters").addEventListener("click", resetFilters);
document.querySelector("#empty-reset").addEventListener("click", resetFilters);
elements.export.addEventListener("click", () => downloadExport("xlsx"));
elements.exportCsv.addEventListener("click", () => downloadExport("csv"));
elements.exportZip.addEventListener("click", () => downloadExport("zip"));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.activeElement === elements.search) {
    elements.search.value = "";
    state.query = "";
    render();
  }
});

loadFeed();
