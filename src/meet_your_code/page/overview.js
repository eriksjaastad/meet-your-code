// Project overview and visual teaching page for Meet Your Code: draws each language's components,
// answers the five predictable technical questions on a chalkboard with dual-coded visual
// diagrams (D-002, D-028), and supports interactive explanations and Feynman teach-back.
import { renderAnnotatedSource, sourceSummary } from "./annotated.js";
import { titled } from "./code.js";

export const NO_PATH_LABEL = "No path from an entry point found by Meet Your Code";
export const NO_PATH_HINT = "Meet Your Code found nothing that runs this; worth asking your agent";
export const PACKAGES_TITLE = "Packages this project declares";

// [state key, payload field, label]: the component sets a project can have, in this order.
const SECTIONS = [
  ["py", "components", "Python"],
  ["js", "js_components", "JavaScript / TypeScript"],
];

const KIND_LABELS = {
  commands: "Commands",
  "web pages": "Web pages",
  scripts: "Scripts",
  other: "Other",
};

const BADGE_CLASS = {
  env: "ov-badge-env",
  input: "ov-badge-input",
  writes: "ov-badge-writes",
  "calls out": "ov-badge-calls-out",
  model: "ov-badge-model",
};

const BADGE_DESCRIPTIONS = {
  env: "uses environment settings",
  input: "reads user input",
  writes: "writes files",
  "calls out": "network or external program",
  model: "calls LLM SDK",
};

// Hand-drawn inline SVGs matching the Meet Your Code landing page stroke/fill language.
const QUESTION_SVGS = {
  secrets: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><circle cx="16" cy="20" r="9" fill="#f3df86"/><circle cx="15" cy="20" r="2.5" fill="#fbf8f2"/><path d="M25 20h17M36 20v6M41 20v5"/></svg>`,
  network_failures: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><circle cx="24" cy="21" r="12" fill="#f1a9a0"/><path d="M20 6h8M24 6v3M24 21l6-4"/><path d="M9 34c9-3 21-3 30 0"/></svg>`,
  data_and_writes: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="7" width="18" height="26" rx="2" fill="#a9cff2"/><circle cx="21" cy="20" r="1.4" fill="#2b2925"/><path d="M29 20h12M36 15l5 5-5 5"/></svg>`,
  libraries: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="21" width="15" height="12" rx="2" fill="#bfe3d0"/><rect x="26" y="21" width="15" height="12" rx="2" fill="#f3df86"/><rect x="16" y="7" width="16" height="12" rx="2" fill="#a9cff2"/></svg>`,
  architecture: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="7" width="14" height="11" rx="2" fill="#dcd0ee"/><rect x="29" y="7" width="14" height="11" rx="2" fill="#a9cff2"/><rect x="17" y="24" width="14" height="11" rx="2" fill="#f3df86"/><path d="M12 18v8h5M36 18v8h-5"/></svg>`,
};

const BUBBLE_SVG = `<svg viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M7 9c13-1 25-1 34 1 2 0 3 2 3 4l-1 14c0 2-1 4-4 4H23l-8 6 1-6H9c-2 0-3-2-3-4l1-15c0-2 0-4 0-4z" fill="#a9cff2"/><path d="M21 15c1-4 7-4 7 1 0 3-4 3-4 6"/><path d="M24 25v1"/></svg>`;
const PENCIL_SVG = `<svg viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M9 32l5-1 23-23-4-4-23 23z" fill="#f1a9a0"/><path d="M30 7l4 4"/><path d="M8 36c9-2 19 1 31-1"/></svg>`;

const HTML_ENTITIES = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

/** Escape arbitrary text for safe interpolation into HTML text and attribute values. */
export function esc(value) {
  return String(value ?? "")
    .replace(/[\0-\b\v\f\x0E-\x1F\p{Cs}\uFFFE\uFFFF]/gu, "\uFFFD")
    .replace(/[&<>"']/g, (ch) => HTML_ENTITIES[ch]);
}

/** Return trimmed `url` if it begins with `http://` or `https://`, else `""`. */
export function safeUrl(url) {
  if (typeof url !== "string") return "";
  const trimmed = url.trim();
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  return "";
}

export { titled };

const list = (value) => (Array.isArray(value) ? value : []);

// Map a component group kind to its CSS badge class name.
function kindClass(kind) {
  if (kind === "commands") return "ov-kind-commands";
  if (kind === "web pages") return "ov-kind-web-pages";
  if (kind === "scripts") return "ov-kind-scripts";
  return "ov-kind-other";
}

// Format count `n` with singular `one` or plural `many`.
function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

/** The component sets present in the payload, as {key, label, info}. */
export function sections(data) {
  return SECTIONS.filter(([, field]) => data?.[field] && typeof data[field] === "object").map(
    ([key, field, label]) => ({ key, label, info: data[field] })
  );
}

// Resolve the relative source file path that owns `member`.
function fileOf(member, boxes) {
  return boxes[member.id]?.file || member.file || String(member.id).split(":")[0];
}

// Group a list of component or no-path `members` by their owning source file in insertion order.
function byFile(members, boxes) {
  const grouped = new Map();
  for (const member of members) {
    const file = fileOf(member, boxes);
    if (!grouped.has(file)) grouped.set(file, []);
    grouped.get(file).push(member);
  }
  return [...grouped.entries()];
}

// Render an `.ov-notice` banner: `title` and its count, then `meaning`, one plain line on what it is and whether it
// matters, with the exact `items` folded under it (#9400), so a newcomer reads the meaning before any list. `""` when
// `items` is empty.
function notice(title, meaning, items, role = "status") {
  return items.length
    ? `<div class="ov-notice" role="${role}"><strong>${esc(title)} (${items.length}).</strong> <span>${esc(meaning)}</span><details class="ov-notice-list"><summary>Show ${items.length === 1 ? "it" : `all ${items.length}`}</summary><ul class="ov-detail-list">${items
        .map((item) => `<li class="mono">${esc(item)}</li>`)
        .join("")}</ul></details></div>`
    : "";
}

// What the chart could not show is about the chart, not a fault found in the code.
const NOT_A_FAULT = "This is a gap in the chart, not a fault found in your code.";
const REACHING_NOTHING = `Each of these is a way to run code (a page, command or script), but Meet Your Code found no function of yours that it calls by name, so the chart has nothing to draw here. ${NOT_A_FAULT}`;
const NOT_PROVEN = `This looks like a page, command or script, but Meet Your Code could not confirm it, so it is not in the chart. ${NOT_A_FAULT}`;

/** Render the project overview header with counts and compact notices for any unread, skipped, or unproven items;
 * with `learnable`, a link to the "Am I learning?" view (#9328) and beside it one down to how lessons reach you
 * (#9398), which the page shows only once that panel is drawn. */
export function renderHeader(data, learnable = false) {
  const found = sections(data);
  const boxes = data?.boxes && typeof data.boxes === "object" ? data.boxes : {};
  const comps = found.reduce((n, s) => n + list(s.info.components).length, 0);
  const summary = [
    plural(comps, "component", "components"),
    plural(list(data?.files).length, "file", "files"),
    plural(Object.keys(boxes).length, "function / class", "functions / classes"),
    plural(list(data?.packages).length, "package", "packages"),
  ];
  const jsError = data?.js_error
    ? `<div class="ov-notice ov-error" role="alert"><strong>JavaScript / TypeScript was not charted.</strong> <span>The chart and the lessons leave that code out.</span><details class="ov-notice-list"><summary>Why</summary><p class="mono">${esc(
        data.js_error
      )}</p></details></div>`
    : "";
  const notices = [
    jsError,
    notice("Files Meet Your Code could not read", "What they do is left out of the chart and the lessons.", list(data?.not_read), "alert"),
    ...found.flatMap((s) => [
      notice(`${s.label}: ways to run code with nothing to draw`, REACHING_NOTHING, list(s.info.entries_reaching_nothing)),
      notice(`${s.label}: possible starting points left out`, NOT_PROVEN, list(s.info.not_proven)),
    ]),
    notice("Folders left out", "Tests, installed packages and build output are not charted, so what is in them is not shown.", list(data?.skipped)),
  ]
    .filter(Boolean)
    .join("");
  return `
    <header class="ov-header">
      <div class="ov-title-row">
        <h1 class="ov-title">${esc(data?.project || "Project")}</h1>
        <span class="ov-lang-tag">${esc(found.map((s) => s.label).join(" + ") || "No components")}</span>
        ${learnable ? `<button type="button" class="ov-back-btn ov-learning-link" data-action="open-learning">${esc(LEARNING_TITLE)}</button>${settingsLink("ov-back-btn")}` : ""}
      </div>
      <p class="ov-summary">${esc(summary.join(" · "))}</p>
      ${notices ? `<div class="ov-notices-row">${notices}</div>` : ""}
    </header>
  `;
}

/** Render the sidebar listing declared project packages, their registry links, and any unreadable manifests. */
export function renderPackages(packages, unreadable = [], read = [], notRead = []) {
  const items = list(packages);
  const missed = list(unreadable);
  const from = list(read).length
    ? `<p class="ov-card-meta">From ${esc(list(read).join(", "))} in the project folder only.</p>`
    : `<p class="ov-card-meta">No pyproject.toml, requirements.txt or package.json found.</p>`;
  const body = items.length
    ? `<ul class="ov-pkg-list">${items
        .map((pkg) => {
          const href = safeUrl(pkg?.url);
          const nameHtml = href
            ? `<a class="ov-pkg-link mono" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(pkg.name)}</a>`
            : `<span class="ov-pkg-link mono">${esc(pkg?.name ?? "")}</span>`;
          const specHtml = pkg?.spec ? `<span class="ov-pkg-spec mono">${esc(pkg.spec)}</span>` : "";
          const scopeTag = pkg?.dev
            ? `<span class="ov-tag-dev">dev</span>`
            : `<span class="ov-tag-runtime">runtime</span>`;
          const extraTags = list(pkg?.tags)
            .map((tag) => `<span class="ov-tag-reg">${esc(tag)}</span>`)
            .join("");
          const regTag = pkg?.registry ? `<span class="ov-tag-reg">${esc(pkg.registry)}</span>` : "";
          const summaryText = typeof pkg?.summary === "string" ? pkg.summary.trim() : "";
          const summaryHtml = summaryText ? `<p class="pkg-summary">${esc(summaryText)}</p>` : "";
          return `
            <li class="ov-pkg-item">
              <div class="ov-pkg-top">${nameHtml}${specHtml}</div>
              ${summaryHtml}
              <div class="ov-pkg-tags">${scopeTag}${extraTags}${regTag}</div>
            </li>
          `;
        })
        .join("")}</ul>`
    : missed.length
      ? ""
      : list(read).length
        ? `<p class="ov-card-meta">No packages declared there.</p>`
        : "";
  const missedHtml = missed.length
    ? `<div class="ov-notice" role="alert"><strong>Could not read:</strong> ${esc(
        missed.join(", ")
      )}. The packages it declares are not listed.</div>`
    : "";
  return `
    <aside class="ov-sidebar ov-packages" aria-label="${esc(PACKAGES_TITLE)}">
      <h2>${esc(PACKAGES_TITLE)} <span class="ov-count">${items.length}</span></h2>
      ${from}
      ${missedHtml}
      ${notice("Declared there but not read", "These lines point to more packages that Meet Your Code did not follow, so those are not listed.", list(notRead))}
      ${body}
    </aside>
  `;
}

/** Render one function or class detail card (`box`). In `vibe` mode, hides raw `Expert:` code syntax to keep reading light. */
export function renderFunctionCard(box, allBoxes = {}, extraMeta = "", mode = "pro") {
  if (!box || typeof box !== "object") return "";
  const lines =
    Array.isArray(box.lines) && box.lines.length === 2 ? `lines ${box.lines[0]}–${box.lines[1]}` : "";
  const whyHtml = extraMeta ? `<p class="ov-fn-why">${esc(extraMeta)}</p>` : "";

  const badges = list(box.badges);
  const badgesHtml = badges.length
    ? `<div class="ov-badges">${badges
        .map((badge) => {
          const cls = BADGE_CLASS[badge] || "";
          const desc = BADGE_DESCRIPTIONS[badge] ? ` title="${esc(BADGE_DESCRIPTIONS[badge])}"` : "";
          return `<span class="ov-badge ${cls}"${desc}>${esc(badge)}</span>`;
        })
        .join("")}</div>`
    : "";

  const plainHtml = list(box.plain)
    .filter((line) => typeof line === "string")
    .map((line) => `<p class="ov-plain">${esc(line)}</p>`)
    .join("");

  const provenHtml =
    typeof box.proven === "string" && box.proven ? `<p class="ov-proven">${esc(box.proven)}</p>` : "";

  const secNotes = list(box.security).filter((note) => note && typeof note.plain === "string");
  const securityHtml = secNotes.length
    ? `<div class="ov-security">
        <p class="ov-security-head">Security: ${plural(secNotes.length, "thing", "things")} to know</p>
        ${secNotes
          .map((note, idx) => {
            if (mode === "vibe") {
              return `<div class="ov-security-item">
                <p><strong>${idx + 1}. ${esc(titled(note.fact))}</strong></p>
                <p>${esc(note.plain)}</p>
              </div>`;
            }
            const expertHtml =
              typeof note.expert === "string" && note.expert
                ? `<p><strong>Expert:</strong> ${esc(note.expert)}</p>`
                : "";
            return `<div class="ov-security-item">
              <p><strong>${idx + 1}. ${esc(titled(note.fact))}</strong></p>
              <p><strong>Plain:</strong> ${esc(note.plain)}</p>
              ${expertHtml}
            </div>`;
          })
          .join("")}
      </div>`
    : "";

  const calls = list(box.calls);
  const shownCalls = mode === "vibe" ? calls.slice(0, 4) : calls;
  const hiddenCalls = calls.length - shownCalls.length;
  const callsHtml = calls.length
    ? `<div class="ov-calls"><strong>Calls:</strong> ${shownCalls
        .map((calleeId) => {
          const target = allBoxes[calleeId];
          const label = target
            ? target.file && target.file !== box.file
              ? `${target.name} (${target.file})`
              : target.name
            : calleeId;
          return `<span class="ov-call-chip mono">${esc(label)}</span>`;
        })
        .join("")}${hiddenCalls > 0 ? `<span class="ov-call-chip">+${hiddenCalls} more</span>` : ""}</div>`
    : "";

  const restHtml = typeof box.rest === "string" && box.rest ? `<p class="ov-rest">${esc(box.rest)}</p>` : "";
  const sourceHtml =
    typeof box.text === "string" && box.text.length > 0
      ? `<details class="ov-source">
        <summary>${esc(sourceSummary(box, mode))}</summary>
        ${renderAnnotatedSource(box, mode)}
        ${restHtml}
      </details>`
      : "";

  return `
    <article class="ov-fn-card" data-box-id="${esc(box.id)}">
      <div class="ov-fn-head">
        <span class="ov-fn-name mono">${esc(box.name)}</span>
        ${lines ? `<span class="ov-fn-lines mono">${esc(lines)}</span>` : ""}
      </div>
      ${whyHtml}
      ${badgesHtml}
      ${plainHtml}
      ${provenHtml}
      ${securityHtml}
      ${callsHtml}
      ${sourceHtml}
    </article>
  `;
}

// Render the breadcrumb bar with a Back button and `trail` HTML.
function back(trail) {
  return `
    <div class="ov-breadcrumb">
      <button type="button" class="ov-back-btn" data-action="back">&larr; Back</button>
      <span>${trail}</span>
    </div>
  `;
}

// Build the tab descriptors (component groups, shared helpers, and no-path definitions) for a language `info`.
function tabsOf(info) {
  return [
    ...list(info.groups).map((g) => ({
      id: `group:${g.kind}`,
      label: KIND_LABELS[g.kind] || g.kind,
      count: list(g.components).length,
      unit: ["component", "components"],
    })),
    { id: "shared", label: "Shared helpers", count: list(info.shared).length, unit: ["file", "files"] },
    {
      id: "no_path_found",
      label: NO_PATH_LABEL,
      count: list(info.no_path_found).length,
      unit: ["function / class", "functions / classes"],
    },
  ];
}

// Human-readable label for a tab identifier (`shared`, `no_path_found`, or `group:<kind>`).
function tabLabel(tab) {
  if (tab === "shared") return "Shared helpers";
  if (tab === "no_path_found") return NO_PATH_LABEL;
  const kind = String(tab).replace(/^group:/, "");
  return KIND_LABELS[kind] || kind;
}

// Render the Python / JavaScript language switcher when a project has components in both languages.
function renderSwitcher(found, section) {
  return found.length > 1
    ? `<nav class="ov-tabs" aria-label="Languages">${found
        .map(
          (s) =>
            `<button type="button" class="ov-tab" data-action="select-section" data-section="${esc(s.key)}" aria-pressed="${
              s.key === section.key ? "true" : "false"
            }">${esc(s.label)} <span class="ov-count">${list(s.info.components).length}</span></button>`
        )
        .join("")}</nav>`
    : "";
}

// The first screen: one card per group, so a big project opens as a handful of groups;
// a group holding parts the merge changed says how many (#9326).
function renderGroups(found, section, changed = new Set()) {
  const language = LANGUAGES[section.key];
  const counts = {};
  for (const comp of list(section.info.components)) {
    const tab = `group:${comp.kind}`;
    if (changed.has(`component:${language}:${comp.name}`)) counts[tab] = (counts[tab] || 0) + 1;
  }
  counts.shared = list(section.info.shared).filter((s) => changed.has(`shared:${language}:${s.file || s.name}`)).length;
  const cards = tabsOf(section.info)
    .map(
      (tab) => `
        <button type="button" class="${counts[tab.id] ? "ov-card ov-changed" : "ov-card"}" data-action="select-tab" data-tab="${esc(tab.id)}">
          <div class="ov-card-head"><span class="ov-card-title">${esc(tab.label)}</span>${
            counts[tab.id] ? `<span class="ov-changed-badge">${esc(`${counts[tab.id]} changed`)}</span>` : ""
          }</div>
          <div class="ov-card-meta">${esc(plural(tab.count, ...tab.unit))}</div>
        </button>
      `
    )
    .join("");
  return `<h2 class="ov-section-head">Explore the parts of your app</h2>${renderSwitcher(found, section)}<div class="ov-grid">${cards}</div>`;
}

// Render the horizontal group navigation tabs above an opened group view.
function renderTabs(found, section, state) {
  return `${renderSwitcher(found, section)}
    <nav class="ov-tabs" aria-label="Component groups">
      ${tabsOf(section.info)
        .map(
          (tab) =>
            `<button type="button" class="ov-tab" data-action="select-tab" data-tab="${esc(tab.id)}" aria-pressed="${
              state.tab === tab.id ? "true" : "false"
            }">${esc(tab.label)} <span class="ov-count">${tab.count}</span></button>`
        )
        .join("")}
    </nav>
  `;
}

// Render a single component's lesson and file grid, or the function cards inside one opened `state.file`.
function renderComponent(comp, boxes, state, lessonHtml = "") {
  const members = list(comp.members);
  const files = byFile(members, boxes);
  const kind = KIND_LABELS[comp.kind] || comp.kind;
  const opened = state.file && files.find(([file]) => file === state.file);
  if (opened) {
    const [file, inFile] = opened;
    return `
      ${back(`${esc(kind)} / ${esc(comp.name)} / <strong class="mono">${esc(file)}</strong>`)}
      <div class="ov-detail-header">
        <h2 class="mono">${esc(file)}</h2>
        <div class="ov-card-meta">${esc(plural(inFile.length, "function / class", "functions / classes"))} in ${esc(comp.name)}</div>
      </div>
      <div class="ov-fn-list">${inFile.map((m) => renderFunctionCard(boxes[m.id], boxes, m.why || "", state.mode)).join("")}</div>
    `;
  }
  const ways = list(comp.ways_in);
  const cards = files.length
    ? `<div class="ov-grid">${files
        .map(
          ([file, inFile]) => `
            <button type="button" class="ov-card" data-action="open-file" data-file="${esc(file)}">
              <div class="ov-card-head"><span class="ov-card-title mono">${esc(file)}</span></div>
              <div class="ov-card-meta">${esc(plural(inFile.length, "function / class", "functions / classes"))}</div>
            </button>
          `
        )
        .join("")}</div>`
    : `<p class="ov-empty">This component has no charted functions or classes.</p>`;
  return `
    ${back(`${esc(kind)} / <strong>${esc(comp.name)}</strong>`)}
    <div class="ov-detail-header">
      <h2>
        <span>${esc(comp.name)}</span>
        <span class="ov-kind-badge ${kindClass(comp.kind)}">${esc(comp.kind)}</span>
      </h2>
      <div class="ov-card-meta">${esc(plural(files.length, "file", "files"))} · ${esc(
    plural(members.length, "function / class", "functions / classes")
  )}</div>
      ${ways.length ? `<ul class="ov-detail-list">${ways.map((w) => `<li class="mono">${esc(w)}</li>`).join("")}</ul>` : ""}
    </div>
    ${lessonHtml}
    ${cards}
  `;
}

// Render one shared-helper file `item`: its lesson, then its function cards with the components that reach each.
function renderShared(item, boxes, mode = "vibe", lessonHtml = "") {
  const cards = list(item.members)
    .map((member) => {
      const reasons = Array.isArray(member.used_by)
        ? `used by ${member.used_by.join(", ")}`
        : member.used_by && typeof member.used_by === "object"
          ? Object.entries(member.used_by)
              .map(([c, why]) => `${c}: ${why}`)
              .join("; ")
          : "";
      return renderFunctionCard(boxes[member.id], boxes, reasons, mode);
    })
    .join("");
  return `
    ${back(`Shared helpers / <strong>${esc(item.name)}</strong>`)}
    <div class="ov-detail-header">
      <h2>
        <span class="mono">${esc(item.file || item.name)}</span>
        <span class="ov-kind-badge ov-kind-shared">shared</span>
      </h2>
      <div class="ov-card-meta">Used by: ${esc(list(item.used_by).join(", "))}</div>
    </div>
    ${lessonHtml}
    <div class="ov-fn-list">${cards}</div>
  `;
}

// Render the definitions with no static call path from a detected entry point, grouped by file.
function renderNoPath(info, boxes, mode = "vibe") {
  const files = byFile(list(info.no_path_found), boxes);
  const intro = `
    <div class="ov-detail-header">
      <h2>${esc(NO_PATH_LABEL)}</h2>
      <p class="ov-soft-hint">${esc(NO_PATH_HINT)}</p>
      <div class="ov-card-meta">
        Meet Your Code did not find a static call path from a detected entry point to these definitions.
        This does not mean they are unused — dynamic calls, callbacks, plugins, or external callers are not followed.
      </div>
    </div>
  `;
  const body = files.length
    ? files
        .map(
          ([file, members]) => `
            <section class="ov-file-section">
              <h3 class="ov-file-heading mono">
                <span>${esc(file)}</span>
                <span class="ov-count">${plural(members.length, "item", "items")}</span>
              </h3>
              <div class="ov-fn-list">${members.map((m) => renderFunctionCard(boxes[m.id], boxes, "", mode)).join("")}</div>
            </section>
          `
        )
        .join("")
    : `<p class="ov-empty">Every charted definition was reached from at least one detected entry point.</p>`;
  return `${intro}${body}`;
}

// Render the component cards belonging to one group `kind` (`commands`, `web pages`, `scripts`, or `other`);
// the ones the merge changed (#9326) come first and are marked.
function renderGroup(info, boxes, kind, isChanged = () => false) {
  const comps = new Map(list(info.components).map((c) => [c.name, c]));
  const group = list(info.groups).find((g) => g.kind === kind);
  const cards = list(group?.components)
    .map((name) => comps.get(name))
    .filter(Boolean)
    .sort((a, b) => isChanged(b.name) - isChanged(a.name))
    .map((comp) => {
      const members = list(comp.members);
      const files = new Set(members.map((m) => fileOf(m, boxes))).size;
      const ways = list(comp.ways_in);
      const preview = ways.slice(0, 2);
      const waysHtml = preview.length
        ? `<ul class="ov-card-ways">${preview.map((w) => `<li class="mono">${esc(w)}</li>`).join("")}${
            ways.length > preview.length ? `<li>+${ways.length - preview.length} more</li>` : ""
          }</ul>`
        : "";
      return `
        <button type="button" class="${isChanged(comp.name) ? "ov-card ov-changed" : "ov-card"}" data-action="open-component" data-component="${esc(comp.name)}">
          <div class="ov-card-head">
            <span class="ov-card-title">${esc(comp.name)}</span>
            ${isChanged(comp.name) ? `<span class="ov-changed-badge">changed</span>` : ""}
            <span class="ov-kind-badge ${kindClass(comp.kind)}">${esc(comp.kind)}</span>
          </div>
          <div class="ov-card-meta">${esc(plural(files, "file", "files"))} · ${esc(
        plural(members.length, "function / class", "functions / classes")
      )}</div>
          ${waysHtml}
        </button>
      `;
    })
    .join("");
  return cards ? `<div class="ov-grid">${cards}</div>` : `<p class="ov-empty">No components in this group.</p>`;
}

export const QUESTIONS_TITLE = "Questions you'll be asked";
export const CARDS_SHOWN = 12; // a question can point at dozens of functions; more than this buries the answer
export const MODES = [
  ["vibe", "Vibe coder"],
  ["pro", "Pro"],
];

// The saved Vibe/Pro choice.
const MODE_KEY = "meet-your-code-mode";

// The remembered mode: a per-viewer convenience, so a blocked or empty storage just means "vibe".
export const modeStore = {
  get() {
    try {
      return globalThis.localStorage?.getItem(MODE_KEY) === "pro" ? "pro" : "vibe";
    } catch {
      return "vibe";
    }
  },
  set(mode) {
    try {
      globalThis.localStorage?.setItem(MODE_KEY, mode);
    } catch {
      // A private window or blocked storage: the switch still works for this visit.
    }
  },
};

function renderModes(mode) {
  return `<div class="ov-modes" role="group" aria-label="How to explain">${MODES.map(
    ([value, label]) =>
      `<button type="button" class="ov-tab" data-action="set-mode" data-mode="${value}" aria-pressed="${
        mode === value ? "true" : "false"
      }">${esc(label)}</button>`
  ).join("")}</div>`;
}

// Short parser-proven count badge for a question card in the Questions rail, or `""` when counts are absent.
function questionPill(q) {
  const c = q?.counts;
  if (!c || typeof c !== "object") {
    const keys = list(q?.named_keys);
    return keys.length ? plural(keys.length, "named key", "named keys") : "";
  }
  if (q.id === "secrets") {
    if (c.named_keys) return plural(c.named_keys, "named key", "named keys");
    return plural(c.total ?? 0, "env read", "env reads");
  }
  if (q.id === "network_failures") {
    if (!c.total) return "0 outbound calls";
    const unknown = c.unknown_catch ? ` · ${c.unknown_catch} unproven` : "";
    return `${c.caught ?? 0} in try · ${c.uncaught ?? 0} open${unknown}`;
  }
  if (q.id === "data_and_writes") {
    return `${plural(c.entry_components ?? 0, "entry", "entries")} · ${plural(c.write_boxes ?? 0, "write", "writes")}`;
  }
  if (q.id === "libraries") {
    return `${c.runtime ?? 0} runtime · ${c.dev ?? 0} dev`;
  }
  if (q.id === "architecture") {
    return `${plural(c.components ?? 0, "part", "parts")} · ${c.shared_files ?? 0} shared`;
  }
  return "";
}

function questionIcon(id) {
  return QUESTION_SVGS[id] || QUESTION_SVGS.architecture;
}

/** The panel of questions a technical person may ask, from `/teach.json` (`teach`), or a notice when it failed. */
export function renderQuestions(teach, state = {}) {
  if (teach === undefined || teach === null) return "";
  if (teach.error) {
    return `<aside class="ov-sidebar ov-questions" aria-label="${esc(QUESTIONS_TITLE)}">
      <h2>${esc(QUESTIONS_TITLE)}</h2>
      <p class="ov-error" role="alert">Could not load the questions: ${esc(teach.error)}</p>
    </aside>`;
  }
  const items = list(teach.questions).filter((q) => q && typeof q.id === "string");
  return `<aside class="ov-sidebar ov-questions" aria-label="${esc(QUESTIONS_TITLE)}">
    <h2>${esc(QUESTIONS_TITLE)}</h2>
    ${renderModes(state.mode)}
    <p class="ov-card-meta">Pick a question to see your plain-English answer, visual map, and practice box.</p>
    <ol class="ov-question-list">${items
      .map((q) => {
        const pill = questionPill(q);
        return `<li><button type="button" class="ov-question" data-action="select-question" data-question="${esc(
          q.id
        )}" aria-pressed="${state.question === q.id ? "true" : "false"}">${questionIcon(q.id)}<span class="ov-q-body"><span class="ov-q-text">${esc(
          q.question
        )}</span>${pill ? `<span class="ov-q-pill">${esc(pill)}</span>` : ""}</span></button></li>`;
      })
      .join("")}</ol>
  </aside>`;
}

// Five angles cycled by the "Explain it a different way" button (#9293); Pro view stays on the mode switch.
export const ANGLES = ["analogy", "visual", "pseudocode", "story", "example"];

const strings = (items) => list(items).filter((x) => typeof x === "string");


// Who wrote these words: Meet Your Code from the parsed code, or the user's AI model (which Meet Your Code did not check).
function sourceLine(result) {
  return result?.source === "model"
    ? `<p class="ov-card-meta">Written by your AI model from the facts Meet Your Code found; its wording was not checked.</p>`
    : `<p class="ov-card-meta">Written by Meet Your Code from what it read in your code.</p>`;
}

/** The lesson `explain` returned, or the error that stopped it. */
export function renderLesson(result) {
  if (!result) return "";
  if (result.error) return `<p class="ov-error" role="alert">Could not explain this: ${esc(result.error)}</p>`;
  if (result.pending) return `<p class="ov-card-meta" role="status">Working on it…</p>`;
  const angle = typeof result.angle === "string" && result.angle ? `<p class="ov-lesson-angle"><strong>${esc(result.angle)}</strong></p>` : "";
  const showAnalogy =
    result.analogy &&
    (result.source === "model" || !result.style || result.style === "analogy") &&
    !String(result.lesson).includes(result.analogy);
  return `<div class="ov-lesson">
    ${angle}
    ${sourceLine(result)}
    <p>${esc(result.lesson)}</p>
    ${showAnalogy ? `<p class="ov-lesson-analogy"><em>${esc(result.analogy)}</em></p>` : ""}
    ${result.check_question ? `<p class="ov-lesson-prompt"><strong>Try explaining it back:</strong> ${esc(result.check_question)}</p>` : ""}
  </div>`;
}

const VERDICT_TEXT = {
  solid: "Your AI model judged every fact you gave as right.",
  partial: "Your AI model judged what you said as right, with some facts left out.",
  needs_review: "Your AI model judged something wrong or missing. Look again at the facts below.",
};

// Teach-back items (#9297): what the code does, and the lines it was parsed from. Every fact is
// checked; a long list shows its first few and says how many more there are.
const SHOWN_FACTS = 8;
function facts(title, items) {
  const rows = list(items).filter((x) => x && typeof x.text === "string");
  if (!rows.length) return "";
  const where = (x) => (typeof x.where === "string" && x.where ? ` <span class="ov-where">${esc(x.where)}</span>` : "");
  const more = rows.length > SHOWN_FACTS ? `<li>…and ${rows.length - SHOWN_FACTS} more</li>` : "";
  return `<p><strong>${esc(title)}</strong></p><ul>${rows.slice(0, SHOWN_FACTS).map((x) => `<li>${esc(x.text)}${where(x)}</li>`).join("")}${more}</ul>`;
}

// At most three points an answer left out (#9492), each one plain sentence naming its place in words, never line numbers.
const SHOWN_POINTS = 3;
function points(title, items) {
  const rows = list(items).filter((x) => typeof x?.point === "string" || typeof x?.text === "string");
  if (!rows.length) return "";
  return `<p><strong>${esc(title)}</strong></p><ul>${rows.slice(0, SHOWN_POINTS).map((x) => `<li>${esc(x.point ?? x.text)}</li>`).join("")}</ul>`;
}

export const OFFLINE_NOTE = "Offline, Meet Your Code can't tell whether your explanation is right; it can only show what your code does.";

/** A teach-back result. Offline (`not_checked`) it never says right or wrong: it opens with what the part does in plain
 * words, then at most three points the answer did not mention, then says once that it can't judge the answer (#9492). */
export function renderCheck(result, answer = "") {
  // The question's answer is often already on the page: point at it rather than print it twice.
  const codeDoes = (text) =>
    text && text === answer
      ? `<p>Compare your words with the answer above.</p>`
      : `<p class="ov-answer">${esc(text)}</p>`;
  if (!result) return "";
  if (result.error) return `<p class="ov-error" role="alert">Could not check this: ${esc(result.error)}</p>`;
  if (result.pending) return `<p class="ov-card-meta" role="status">Checking…</p>`;
  // Only a model's judgement is ever shown as a verdict; anything else reads as unchecked, never as a pass.
  if (result.source !== "model" || !Object.hasOwn(VERDICT_TEXT, result.verdict)) {
    return `<div class="ov-check" data-verdict="not_checked">
      ${codeDoes(result.what_the_code_does)}
      ${points("You named these. Check you said what the code does:", result.named)}
      ${points("Your answer didn't mention:", result.missed)}
      ${facts("Not found in your code:", result.not_found)}
      <p class="ov-card-meta">${OFFLINE_NOTE}</p>
    </div>`;
  }
  return `<div class="ov-check" data-verdict="${esc(result.verdict)}">
    ${sourceLine(result)}
    <p><strong>${esc(VERDICT_TEXT[result.verdict])}</strong></p>
    ${facts("You got these right:", result.right)}
    ${facts("You got these wrong:", result.wrong)}
    ${facts("You missed these:", result.missed)}
    ${facts("Not found in your code:", result.not_found)}
    ${result.coach_reply ? `<p>${esc(result.coach_reply)}</p>` : ""}
    <p class="ov-card-meta">What the code does: ${esc(result.what_the_code_does)}</p>
  </div>`;
}

// Break a multi-sentence Vibe answer into a bold chalkboard lead + short scannable bullets.
function renderChalkAnswer(text, mode) {
  const raw = String(text ?? "");
  if (mode === "pro") {
    return `<p class="ov-answer mono" data-mode="pro">${esc(raw)}</p>`;
  }
  const sentences = raw
    .trim()
    .split(/(?<=[.!?])\s+(?=[A-Z0-9"'])/)
    .filter(Boolean);
  if (sentences.length <= 1) {
    return `<p class="ov-answer" data-mode="vibe">${esc(raw)}</p>`;
  }
  const [lead, ...rest] = sentences;
  return `<div class="ov-answer" data-mode="vibe">
    <p class="ov-ans-lead">${esc(lead)}</p>
    <ul class="ov-ans-points">${rest.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
  </div>`;
}

const CHALK_STROKE = { chalk: "#f1ede3", yellow: "#f3df86", blue: "#a9cff2", muted: "#b9c4be" };

function clipText(raw, max) {
  const chars = [...String(raw ?? "")];
  return esc(chars.length > max ? `${chars.slice(0, max - 1).join("")}…` : chars.join(""));
}

function chalkBox(x, y, w, h, title, sub = "", tone = "chalk", dashed = false, bigNum = null) {
  const col = CHALK_STROKE[tone] || CHALK_STROKE.chalk;
  const dash = dashed ? ' stroke-dasharray="6 4"' : "";
  const cx = x + w / 2;
  const maxChars = Math.max(8, Math.floor((w - 16) / 7.4));
  const body =
    bigNum !== null
      ? `<text x="${cx}" y="${y + 30}" text-anchor="middle" fill="${col}" font-family="Kalam, cursive" font-size="24" font-weight="700">${esc(bigNum)}</text>
         <text x="${cx}" y="${y + 50}" text-anchor="middle" fill="#f1ede3" font-size="13" font-weight="700">${clipText(title, maxChars)}</text>
         ${sub ? `<text x="${cx}" y="${y + 66}" text-anchor="middle" fill="#d3dcd6" font-size="11.5">${clipText(sub, maxChars + 2)}</text>` : ""}`
      : `<text x="${cx}" y="${y + (sub ? 29 : 38)}" text-anchor="middle" fill="${col}" font-family="Kalam, cursive" font-size="15" font-weight="700">${clipText(title, maxChars)}</text>
         ${sub ? `<text x="${cx}" y="${y + 50}" text-anchor="middle" fill="#e6ece8" font-size="12.5">${clipText(sub, maxChars + 2)}</text>` : ""}`;
  return `<g>
    <rect x="${x + 1.5}" y="${y + 1.5}" width="${w}" height="${h}" rx="9" fill="none" stroke="${col}" stroke-opacity="0.26" stroke-width="1.4"${dash}/>
    <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="9" fill="rgba(255,255,255,0.03)" stroke="${col}" stroke-width="2.2"${dash}/>
    ${body}
  </g>`;
}

function chalkLink(x1, y1, x2, y2, proven = true) {
  if (!proven) {
    const mx = (x1 + x2) / 2;
    const my = (y1 + y2) / 2;
    return `<g aria-hidden="true" stroke="#b9c4be" stroke-width="1.8" stroke-linecap="round">
      <line x1="${mx - 5}" y1="${my - 5}" x2="${mx + 5}" y2="${my + 5}"/><line x1="${mx + 5}" y1="${my - 5}" x2="${mx - 5}" y2="${my + 5}"/>
    </g>`;
  }
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len;
  const uy = dy / len;
  const px = -uy * 5;
  const py = ux * 5;
  const bx = x2 - ux * 7;
  const by = y2 - uy * 7;
  return `<g aria-hidden="true" fill="none" stroke="#f3df86" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
    <path d="M${x1} ${y1} L${x2} ${y2}"/><path d="M${bx + px} ${by + py} L${x2} ${y2} L${bx - px} ${by - py}"/>
  </g>`;
}

function chalkPic(kind, tag, aria, svgInner, captionHtml) {
  return `<figure class="ov-chalk-pic" data-pic="${kind}">
    <div class="ov-chalk-frame">
      <span class="ov-chalk-tag">${esc(tag)}</span>
      <svg viewBox="0 0 360 184" role="img" aria-label="${esc(aria)}">${svgInner}</svg>
    </div>
    <figcaption class="ov-chalk-cap">${captionHtml}</figcaption>
  </figure>`;
}

function fmtNames(items, fallback) {
  const clean = strings(items);
  return clean.length ? clean.map(esc).join(", ") : esc(fallback);
}

/** Two chalk pictures per question (`#9294`): Picture 1 (the path data takes) and Picture 2 (the answer drawn simply), strictly from parsed facts (`D-002`). */
export function renderQuestionVisual(q) {
  const c = q?.counts;
  const p = q?.path && typeof q.path === "object" ? q.path : {};
  const namedKeys = strings(p.keys).length ? strings(p.keys) : strings(q?.named_keys);

  if (q?.id === "secrets" && (c || namedKeys.length)) {
    const total = c?.total ?? namedKeys.length;
    const namedCount = c?.named_keys ?? strings(q?.named_keys).length ?? namedKeys.length;
    const dyn = c?.dynamic_keys ?? 0;
    const boxCount = list(q.box_ids).length;
    const entries = strings(p.entries);
    const boxes = strings(p.boxes);
    const leadKey = typeof p.lead_key === "string" && p.lead_key ? p.lead_key : namedKeys[0] || (dyn ? `${dyn} dynamic` : "env key");
    const leadHow = typeof p.lead_how === "string" && p.lead_how ? p.lead_how : "read";
    const mutates = ["set", "default", "write", "remove"].includes(leadHow);
    const howVerb = { check: "checks", remove: "removes", default: "defaults", set: "sets", write: "updates", read: "reads" }[leadHow] || "reads";
    const envConnector =
      leadHow === "check"
        ? `<line x1="165" y1="48" x2="195" y2="48" stroke="#a9cff2" stroke-width="2.1" stroke-dasharray="4 3"/>`
        : mutates
          ? chalkLink(195, 48, 165, 48, true)
          : chalkLink(165, 48, 195, 48, true);
    const pic1Svg = total
      ? `${chalkBox(10, 14, 152, 68, "OS / .env", leadKey, "yellow")}
         ${envConnector}
         ${chalkBox(198, 14, 152, 68, boxCount <= 1 ? "Code box" : `1 of ${boxCount} boxes`, `${howVerb} · ${boxes[0] || "code"}`, "blue")}
         ${chalkLink(180, 108, 250, 84, entries.length > 0)}
         ${chalkBox(60, 110, 240, 64, entries.length ? "Reached from entry" : "No proven entry path", entries[0] || "not reached from entry", entries.length ? "chalk" : "muted", !entries.length)}`
      : `${chalkBox(10, 48, 152, 88, "OS / .env", "0 recognized", "muted", true)}
         ${chalkLink(166, 92, 194, 92, false)}
         ${chalkBox(198, 48, 152, 88, "Charted code", "0 matched", "chalk")}`;
    const moreNamed = Math.max(0, namedCount - namedKeys.length);
    const keyDesc = namedKeys.length
      ? `${fmtNames(namedKeys, "")}${moreNamed ? `, +${moreNamed} more named` : ""}${dyn ? `, +${dyn} dynamic` : ""}`
      : `${dyn} dynamic`;
    const leadStep = boxes.length
      ? entries.length
        ? `Proven example: ${esc(entries[0])} &rarr; ${esc(boxes[0])} (${esc(howVerb)} ${esc(leadKey)}). `
        : `Example box: ${esc(boxes[0])} (${esc(howVerb)} ${esc(leadKey)}; no proven entry path). `
      : "";
    const pic1Cap = total
      ? `${leadStep}Keys (${keyDesc}) across ${fmtNames(boxes, plural(boxCount, "box", "boxes"))}.`
      : `0 recognized environment accesses matched across charted code.`;
    const pic2Svg = `
      ${chalkBox(10, 22, 156, 140, "Named env keys", namedKeys[0] || (total ? "dynamic keys" : "none matched"), "blue", !namedCount, namedCount)}
      <line x1="180" y1="16" x2="180" y2="168" stroke="#b9c4be" stroke-width="1.8" stroke-dasharray="5 5"/>
      ${chalkBox(194, 22, 156, 140, total === 1 ? "Env access" : "Env accesses", plural(boxCount, "marked box", "marked boxes"), "yellow", !total, total)}`;
    const pic2Cap = `${total} recognized environment ${total === 1 ? "access" : "accesses"} (${namedCount} named${dyn ? `, ${dyn} dynamic` : ""}) across ${plural(boxCount, "marked box", "marked boxes")}.`;
    const rawKeys = strings(q?.named_keys);
    const chips = rawKeys.length || dyn
      ? `<div class="ov-key-chips">${rawKeys.map((k) => `<span class="ov-key-chip mono">${esc(k)}</span>`).join("")}${dyn ? `<span class="ov-key-chip">+${dyn} dynamic</span>` : ""}</div>`
      : "";
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures from your code</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "The path environment settings take", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Environment accesses drawn simply", pic2Svg, pic2Cap)}
      </div>
      ${chips}
    </section>`;
  }

  if (q?.id === "network_failures" && c) {
    const total = c.total ?? 0;
    const entries = strings(p.entries);
    const boxes = strings(p.boxes);
    const targets = strings(p.targets);
    const pic1Svg = total
      ? `${chalkBox(10, 14, 152, 68, entries.length ? "Entry door" : "No proven entry", entries[0] || "unreached caller", entries.length ? "chalk" : "muted", !entries.length)}
         ${chalkLink(165, 48, 195, 48, entries.length > 0)}
         ${chalkBox(198, 14, 152, 68, total === 1 ? "1 outbound call" : `1 of ${total} calls`, boxes[0] || "caller", "blue")}
         ${chalkLink(274, 84, 230, 108, true)}
         ${chalkBox(60, 110, 240, 64, "Outside target", targets[0] || "network / command", "yellow")}`
      : `${chalkBox(10, 48, 152, 88, "Charted code", "0 matched", "chalk")}
         ${chalkLink(166, 92, 194, 92, false)}
         ${chalkBox(198, 48, 152, 88, "Network / shell", "0 recognized", "muted", true)}`;
    const leadNet =
      boxes.length && targets.length
        ? entries.length
          ? `Proven example: ${esc(entries[0])} &rarr; ${esc(boxes[0])} &rarr; ${esc(targets[0])}. `
          : `Proven call: ${esc(boxes[0])} &rarr; ${esc(targets[0])} (no proven entry path). `
        : "";
    const pic1Cap = total
      ? `${leadNet}Callers (${fmtNames(boxes, "marked below")}); targets (${fmtNames(targets, "outside")}); entries (${fmtNames(entries, "none proven")}).`
      : `0 recognized HTTP, socket, or subprocess calls matched in the functions read.`;
    const pic2Svg = `
      ${chalkBox(10, 12, 164, 76, "Inside a try block", "wrapped in try", "blue", false, c.caught ?? 0)}
      ${chalkBox(186, 12, 164, 76, "No local try block", "rises to caller", "yellow", false, c.uncaught ?? 0)}
      ${chalkBox(58, 100, 244, 74, "No timeout set", c.unknown_catch ? `${c.unknown_catch} try unproven` : "proven missing or None", (c.no_timeout ?? 0) ? "yellow" : "muted", !(c.no_timeout ?? 0), c.no_timeout ?? 0)}`;
    const unk = c.unknown_catch ? ` ${plural(c.unknown_catch, "call has", "calls have")} no static try/catch proof.` : "";
    const pic2Cap = `${c.caught ?? 0} inside a try block, ${c.uncaught ?? 0} with no local try block, ${c.no_timeout ?? 0} proven missing/None timeout.${esc(unk)}`;
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures across ${plural(total, "outbound call", "outbound calls")}</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "The path outbound calls take", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Outbound call safety drawn simply", pic2Svg, pic2Cap)}
      </div>
    </section>`;
  }

  if (q?.id === "data_and_writes" && c) {
    const entries = strings(p.entries);
    const inputs = strings(p.inputs);
    const writes = strings(p.writes);
    const models = strings(p.models);
    const inEntry = typeof p.input_entry === "string" ? p.input_entry : "";
    const wrEntry = typeof p.write_entry === "string" ? p.write_entry : "";
    const moEntry = typeof p.model_entry === "string" ? p.model_entry : "";
    const toIn = Boolean(inEntry);
    const toWr = Boolean(wrEntry);
    const toMo = Boolean(moEntry);
    const wrCount = c.write_boxes ?? 0;
    const moCount = c.model_boxes ?? 0;
    const entrySub = entries.length === 1 ? entries[0] : `${c.entry_components ?? 0} entry components`;
    const laneSub = (from, arr) => (from && arr[0] ? `${from} → ${arr[0]}` : arr[0] ? `${arr[0]} (unreached)` : "none marked");
    const pic1Svg = `
      ${chalkBox(10, 44, 128, 96, plural(c.entry_components ?? 0, "front door", "front doors"), entrySub, "blue", !(c.entry_components ?? 0))}
      ${chalkLink(141, 72, 174, 36, toIn)}
      ${chalkLink(141, 92, 174, 92, toWr)}
      ${chalkLink(141, 112, 174, 148, toMo)}
      ${chalkBox(178, 8, 172, 50, `Inputs (${c.input_boxes ?? 0})`, laneSub(inEntry, inputs), toIn ? "chalk" : "muted", !toIn)}
      ${chalkBox(178, 67, 172, 50, `Writes (${wrCount})`, laneSub(wrEntry, writes), toWr ? "yellow" : "muted", !toWr)}
      ${chalkBox(178, 126, 172, 50, `AI SDK (${moCount})`, laneSub(moEntry, models), toMo ? "blue" : "muted", !toMo)}`;
    const provenPairs = [
      toIn && inputs[0] && `${esc(inEntry)} &rarr; ${esc(inputs[0])}`,
      toWr && writes[0] && `${esc(wrEntry)} &rarr; ${esc(writes[0])}`,
      toMo && models[0] && `${esc(moEntry)} &rarr; ${esc(models[0])}`,
    ].filter(Boolean);
    const pic1Cap = `Proven call paths: ${provenPairs.length ? provenPairs.join(", ") : "none"}. Front doors (${fmtNames(entries, "none")}); marked inputs (${fmtNames(inputs, "none")}); writes (${fmtNames(writes, "none")}); AI SDK (${fmtNames(models, "none")}).`;
    const pic2Svg = `
      ${chalkBox(10, 12, 164, 76, "Front doors", `${c.input_boxes ?? 0} input reads`, "blue", false, c.entry_components ?? 0)}
      ${chalkBox(186, 12, 164, 76, wrCount === 1 ? "Write-marked box" : "Write-marked boxes", writes[0] || "files, storage, cookies", "yellow", !wrCount, wrCount)}
      ${chalkBox(58, 100, 244, 74, moCount === 1 ? "Calls an AI model" : "Call an AI model", models[0] || "marked below", moCount ? "blue" : "muted", !moCount, moCount)}`;
    const pic2Cap = `Front doors: ${c.entry_components ?? 0}. ${wrCount === 1 ? "Write-marked function (files, browser storage, or cookies)" : "Write-marked functions (files, browser storage, or cookies)"}: ${wrCount}. ${moCount === 1 ? "Function that calls an AI model" : "Functions that call an AI model"}: ${moCount}.`;
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures: what comes in, what goes out</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "Proven paths from front doors to inputs, writes, and AI models", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Front doors, file writes, and AI calls drawn simply", pic2Svg, pic2Cap)}
      </div>
    </section>`;
  }

  if (q?.id === "libraries" && c) {
    const manifests = strings(p.manifests).length ? strings(p.manifests) : strings(q.manifests_read);
    const runtimeNames = strings(p.runtime_names);
    const devNames = strings(p.dev_names);
    const runCount = c.runtime ?? 0;
    const devCount = c.dev ?? 0;
    const pic1Svg = `
      ${chalkBox(10, 48, 134, 88, manifests.length > 1 ? `${manifests.length} manifests` : "Manifests", manifests.join(" + ") || "none found", manifests.length ? "chalk" : "muted", !manifests.length)}
      ${chalkLink(147, 76, 180, 48, manifests.length > 0 && runCount > 0)}
      ${chalkLink(147, 108, 180, 136, manifests.length > 0 && devCount > 0)}
      ${chalkBox(184, 16, 166, 66, `Runtime (${runCount})`, runtimeNames[0] || "none declared", runCount ? "blue" : "muted", !runCount)}
      ${chalkBox(184, 102, 166, 66, `Workbench (${devCount})`, devNames[0] || "none declared", devCount ? "yellow" : "muted", !devCount)}`;
    const pic1Cap = `Declared in ${fmtNames(manifests, "no manifest")} &rarr; runtime (${fmtNames(runtimeNames, `${runCount} packages`)}) and dev (${fmtNames(devNames, `${devCount} packages`)}).`;
    const pic2Svg = `
      ${chalkBox(10, 22, 164, 140, "Shipped in the app", "Needed while running", "blue", !runCount, runCount)}
      ${chalkBox(186, 22, 164, 140, "Workbench tools", "Dev, lint & test only", "yellow", !devCount, devCount)}`;
    const unreadParts = [
      (c.unreadable_manifests ?? 0) > 0 && plural(c.unreadable_manifests, "unreadable manifest", "unreadable manifests"),
      (c.not_read_declarations ?? 0) > 0 && plural(c.not_read_declarations, "unread declaration", "unread declarations"),
    ].filter(Boolean);
    const unreadLib = unreadParts.length ? ` (${unreadParts.join(", ")})` : "";
    const pic2Cap = `${runCount} runtime ${runCount === 1 ? "library ships" : "libraries ship"} in the app; ${devCount} ${devCount === 1 ? "stays" : "stay"} on the workbench${esc(unreadLib)}.`;
    const allPkgs = list(q.items);
    const pkgs = allPkgs.slice(0, 8);
    const morePkgs = allPkgs.length - pkgs.length;
    const shelf = pkgs.length
      ? `<div class="ov-lib-mini-grid">${pkgs
          .map((pkg) => {
            const badge = pkg.dev ? `<span class="ov-tag-dev">dev</span>` : `<span class="ov-tag-runtime">runtime</span>`;
            const sum = typeof pkg.summary === "string" && pkg.summary.trim() ? `<span class="ov-stat-sub">${esc(pkg.summary.trim())}</span>` : "";
            return `<div class="ov-lib-mini"><div class="ov-pkg-top"><strong class="mono">${esc(pkg.name)}</strong>${badge}</div>${sum}</div>`;
          })
          .join("")}${morePkgs > 0 ? `<div class="ov-lib-mini"><span class="ov-stat-sub">+${morePkgs} more</span></div>` : ""}</div>`
      : "";
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures of declared libraries</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "How manifests split into runtime and dev packages", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Runtime vs workbench packages drawn simply", pic2Svg, pic2Cap)}
      </div>
      ${shelf}
    </section>`;
  }

  if (q?.id === "architecture" && c) {
    const compCount = c.components ?? 0;
    const shCount = c.shared_files ?? 0;
    const unrCount = c.no_path_found ?? 0;
    const entryNames = strings(p.entry_names);
    const sharedNames = strings(p.shared_names);
    const unreachedNames = strings(p.unreached_names);
    const pic1Svg = `
      ${chalkBox(10, 14, 152, 68, compCount === 1 ? "1 component" : shCount ? `1 of ${compCount} parts` : `${compCount} components`, entryNames[0] || "0 front doors", "blue", !compCount)}
      ${chalkLink(165, 48, 195, 48, compCount > 0 && shCount > 0)}
      ${chalkBox(198, 14, 152, 68, shCount === 1 ? "1 shared file" : shCount ? `1 of ${shCount} shared` : "0 shared", sharedNames[0] || "none shared", "yellow", !shCount)}
      <line x1="16" y1="96" x2="344" y2="96" stroke="#b9c4be" stroke-width="1.6" stroke-dasharray="5 5"/>
      ${chalkBox(52, 110, 256, 64, `${unrCount} no proven entry path`, unreachedNames[0] || "0 unreached boxes", "muted", true)}`;
    const shPair = compCount > 0 && shCount > 0 && entryNames[0] && sharedNames[0] ? `Proven shared link: ${esc(entryNames[0])} &rarr; ${esc(sharedNames[0])}. ` : "";
    const pic1Cap = `${shPair}Components (${fmtNames(entryNames, `${compCount} total`)}); shared files (${fmtNames(sharedNames, "none")}); separate island with no static path (${fmtNames(unreachedNames, `${unrCount} boxes`)}).`;
    const pic2Svg = `
      ${chalkBox(10, 12, 164, 76, "Main components", `${c.files ?? 0} files · ${c.boxes ?? 0} boxes`, "blue", !compCount, compCount)}
      ${chalkBox(186, 12, 164, 76, "Shared helper files", "Used by 2+ components", "yellow", !shCount, shCount)}
      ${chalkBox(58, 100, 244, 74, "No proven entry path", "Ask your coding agent", "muted", true, unrCount)}`;
    const pic2Cap = `${compCount} main components, ${shCount} shared helper files, and ${unrCount} boxes with no proven entry path.`;
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures of your project map</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "How entry components reach shared files vs unreached boxes", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Project components, shared helpers, and unreached boxes drawn simply", pic2Svg, pic2Cap)}
      </div>
    </section>`;
  }

  return "";
}

// The explain and teach-back cards for question `q`, side-by-side on desktop and stacked on mobile.
function renderTeacher(q, talk = {}, mode = "vibe", answer = "") {
  return `<section class="ov-teacher" aria-label="Learn this">
    <div class="ov-teach-box">
      <div class="ov-teach-head">${BUBBLE_SVG}<h3>Hear it another way</h3></div>
      <div class="ov-teach-controls">
        <button type="button" data-action="explain" data-question="${esc(q.id)}">Explain it a different way</button>
      </div>
      ${renderLesson(talk.lesson)}
    </div>
    <div class="ov-teach-box">
      <div class="ov-teach-head">${PENCIL_SVG}<h3>Practice your answer</h3></div>
      <label for="ov-teach-back">Now explain it in your own words</label>
      <textarea id="ov-teach-back" name="teach_back" rows="3" maxlength="4000" placeholder="Write 1–2 sentences as if someone just asked you how this part works…">${esc(
        talk.text || ""
      )}</textarea>
      <button type="button" data-action="teach-back" data-question="${esc(q.id)}">Check my explanation</button>
      ${renderCheck(talk.check, answer)}
    </div>
  </section>`;
}

// The packet's language name for each component set the page switches between.
const LANGUAGES = { py: "python", js: "javascript" };
const LANGUAGE_LABELS = { python: "Python", javascript: "JavaScript / TypeScript" };

/** The id of the lesson (#9295) for the component or shared helper file `state` has open, or null. */
export function lessonId(state) {
  const language = LANGUAGES[state?.section];
  if (!language || state.question || state.file) return null;
  if (state.component && state.pair) return pairId(language, state.component, state.pair);
  if (state.component) return `component:${language}:${state.component}`;
  if (state.shared) return `shared:${language}:${state.shared}`;
  return null;
}

function findLesson(teach, state) {
  const id = lessonId(state);
  return id ? list(teach?.lessons).find((item) => item?.id === id) : undefined;
}

/** The id teach.pair_lesson takes for how component `a` of `language` and `other` work together (#9296);
 * `other` is "<language>:<name>", as the picker's option values hold it, since the two may differ in language. */
export function pairId(language, a, other) {
  return `pair:${language}:${a}|${other}`;
}

// The other component's name in a picker value "<language>:<name>".
const pairName = (other) => String(other).replace(/^[a-z]+:/, "");

const WALK_NOTE = `<p class="ov-card-meta">Each step is a call written in the step before it; a call inside an if, or in a callback such as a click handler, may not run every time.</p>`;

function walkSteps(steps) {
  return `<ol class="ov-walk-steps">${steps.map((step) => `<li>${esc(step.text)}</li>`).join("")}</ol>`;
}

// The chalkboard a lesson opens with: the question someone asks and the answer from the code.
function lessonBoard(lesson, answer, mode, tag) {
  return `<figure class="ov-board">
      <p class="ov-board-eyebrow">When someone asks you:</p>
      <h2>“${esc(lesson.question)}”</h2>
      <span class="ov-board-tag">${mode === "pro" ? "Pro summary" : tag}</span>
      ${renderChalkAnswer(answer, mode)}
    </figure>`;
}

// Pick a second component to see how the open one works with it (#9296).
function renderPairPicker(lesson, others) {
  if (lesson.kind !== "component" || !others.length) return "";
  return `<div class="ov-pair-pick">
      <h3 class="ov-section-head">How it works with another part</h3>
      <label for="ov-pair-with">Pick another part of your program</label>
      <select id="ov-pair-with" name="pair_with">${others.map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("")}</select>
      <button type="button" data-action="pair">Show the path between them</button>
    </div>`;
}

/** One component's lesson (#9295): what it is for, one real action walked call by call, and the two teacher boxes;
 * `others` are the components it can be paired with, as {value: "<language>:<name>", label} (#9296). */
export function renderComponentLesson(lesson, talk = {}, mode = "vibe", others = []) {
  if (!lesson || typeof lesson.id !== "string") return "";
  const answer = mode === "pro" ? lesson.pro_summary || lesson.vibe_summary : lesson.vibe_summary;
  const steps = list(lesson.walk).filter((step) => typeof step?.text === "string");
  const walk = steps.length
    ? `${WALK_NOTE}${walkSteps(steps)}`
    : `<p class="ov-empty">Meet Your Code has no step-by-step walk into this part: its code is reached in a way the walk does not follow, such as loading a file, building a class or rendering a page.</p>`;
  return `<section class="ov-component-lesson" aria-label="Lesson">
    ${lessonBoard(lesson, answer, mode, "What its code does")}
    <div class="ov-walk">
      <h3 class="ov-section-head">One real action, step by step</h3>
      ${walk}
    </div>
    ${renderPairPicker(lesson, list(others))}
    ${renderTeacher(lesson, talk, mode, answer)}
  </section>`;
}

/** How two components work together (#9296): where they meet, each one's parsed path there, and the teacher boxes. */
export function renderPairLesson(pair, talk = {}, mode = "vibe") {
  if (!pair) return "";
  if (pair.error) return `<p class="ov-error" role="alert">Could not find the path: ${esc(pair.error)}</p>`;
  if (pair.pending || typeof pair.id !== "string") return `<p class="ov-card-meta" role="status">Finding the path…</p>`;
  const answer = mode === "pro" ? pair.pro_summary || pair.vibe_summary : pair.vibe_summary;
  const sides = list(pair.sides)
    .map((side) => {
      const steps = list(side?.walk).filter((step) => typeof step?.text === "string");
      const body = steps.length
        ? walkSteps(steps)
        : `<p class="ov-empty">No step-by-step path from ${esc(side?.part)}: it reaches ${esc(pair.meet)} in a way the walk does not follow, such as loading the file.</p>`;
      return `<div class="ov-walk"><h3 class="ov-section-head">From ${esc(side?.part)} to ${esc(pair.meet)}</h3>${body}</div>`;
    })
    .join("");
  return `<section class="ov-component-lesson" aria-label="Lesson">
    ${lessonBoard(pair, answer, mode, "What the code shows")}
    ${sides ? `${WALK_NOTE}${sides}` : ""}
    ${renderTeacher(pair, talk, mode, answer)}
  </section>`;
}

const SECTION_OF = { python: "py", javascript: "js" };

/** The keys "<kind>:<language>:<name>" of the components and shared helper files a merge changed (#9326), leaving
 * out those taught before and unchanged since (#9349): those are not new. */
function changedParts(changes) {
  return new Set(newParts(changes).filter((p) => typeof p?.name === "string").map((p) => `${p.kind}:${p.language}:${p.name}`));
}

// The parts a lesson teaches as new: every changed part but those the server says were taught and have not changed since.
function newParts(changes) {
  return list(changes?.parts).filter((p) => !p?.taught);
}

export const CHANGES_TITLE = "What changed in this merge";
// A scheduled session's title (#9351): a review covers everything since the last one, a snooze's end what it held.
export const REVIEW_TITLES = {
  daily: "Your daily review",
  weekly: "Your weekly review",
  snooze: "What you built while lessons waited",
};

// The known limit of the marks (changes.py): a few uncommitted setup edits are not checked.
export const MARKS_NOTE = "Marked from the files git says changed; uncommitted setup edits can throw this off.";

// Why the server named no parts: the overview was not drawn from the merge's own code (#9326).
const DRAWN_NOTE = {
  other_commit: "This overview was drawn from a different commit than the merge's last one, so which parts it changed is not shown; its files are listed below.",
  uncommitted: "This overview was drawn while the folder had uncommitted changes to its code, so which parts the merge changed is not shown; its files are listed below.",
};

/** The merge's lesson, at the top of the first screen (#9326): its commits, then the parts it changed, each opening
 * its own lesson, then changed files in no part and deleted files. "" when the page was opened without a merge. */
export function renderChanges(changes, data = {}, teach = undefined, merge = {}) {
  if (!changes) return "";
  const title = REVIEW_TITLES[changes.review] || CHANGES_TITLE;
  const head = `<h2 class="ov-section-head">${esc(title)}</h2>`;
  if (changes.error) {
    return `<section class="ov-changes" aria-label="${esc(title)}">${head}
      <p class="ov-error" role="alert">Could not read what this merge changed: ${esc(changes.error)}</p></section>`;
  }
  const commits = strings(changes.commits);
  const unplaced = DRAWN_NOTE[changes.drawn];
  const total = Number.isInteger(changes.commit_count) ? changes.commit_count : commits.length;
  const parts = list(changes.parts).filter((p) => typeof p?.name === "string" && SECTION_OF[p.language]);
  // Name the language only when the merge changed parts in both.
  const both = new Set(parts.map((p) => p.language)).size > 1;
  // A part taught before and unchanged since (#9349) is marked taught, not taught again as new.
  const card = (p) => {
    const files = strings(p.files);
    const shared = p.kind === "shared";
    const lang = both ? ` (${LANGUAGE_LABELS[p.language] || p.language})` : "";
    // A shared helper's card is titled by its short name, as on the Shared helpers tab.
    const info = data?.[p.language === "python" ? "components" : "js_components"];
    const title = shared ? list(info?.shared).find((x) => (x.file || x.name) === p.name)?.name || p.name : p.name;
    return `<button type="button" class="ov-card ${p.taught ? "ov-taught" : "ov-changed"}" data-action="open-changed" data-section="${esc(SECTION_OF[p.language])}" data-kind="${esc(p.kind)}" data-name="${esc(p.name)}">
          <div class="ov-card-head"><span class="ov-card-title${shared ? " mono" : ""}">${esc(title + lang)}</span>${
            shared ? `<span class="ov-kind-badge ov-kind-shared">shared</span>` : ""
          }${p.taught ? `<span class="ov-taught-badge">taught</span>` : ""}</div>
          <div class="ov-card-meta">${esc(plural(files.length, "file", "files"))} changed: <span class="mono ov-path">${files.map(esc).join(", ")}</span></div>
          <div class="ov-card-meta">${p.taught ? "Unchanged since you were taught it. Open its lesson again" : "Open its lesson"} &rarr;</div>
        </button>`;
  };
  const cards = parts.filter((p) => !p.taught).map(card).join("");
  const taught = parts.filter((p) => p.taught).map(card).join("");
  const named = (title, items) =>
    items.length
      ? `<h3 class="ov-changes-sub">${esc(title)}</h3><ul class="ov-changes-files">${items.map((f) => `<li class="mono">${esc(f)}</li>`).join("")}</ul>`
      : "";
  const more = total > commits.length ? `<li>+${esc(total - commits.length)} more</li>` : "";
  const outside = renderUncharted(changes.uncharted, Boolean(unplaced));
  const shown = new Set(list(changes.uncharted).map((u) => u?.file));
  // The small changes no lesson opened for, as counts, after the commits: the overview before the lessons.
  const quiet = list(changes.quiet).map((q) => q?.what).filter((w) => typeof w === "string");
  return `<section class="ov-changes" aria-label="${esc(title)}">
    ${head}
    ${cards || taught ? `<p class="ov-card-meta">${esc(MARKS_NOTE)}</p>` : ""}
    ${typeof changes.uncharted_error === "string" ? `<p class="ov-error" role="alert">${esc(changes.uncharted_error)}</p>` : ""}
    ${changes.recorded?.error ? `<p class="ov-error" role="alert">Could not note what this lesson taught, so the next one may teach it again: ${esc(changes.recorded.error)}</p>` : ""}
    ${unplaced ? `<p class="ov-notice" role="alert">${esc(unplaced)}</p>` : ""}
    ${commits.length ? `<ul class="ov-changes-commits">${commits.map((c) => `<li>${esc(c)}</li>`).join("")}${more}</ul>` : ""}
    ${quiet.length ? `<p class="ov-card-meta ov-quiet">Small changes, no lesson needed: ${quiet.map(esc).join(", ")}.</p>` : ""}
    ${cards ? `<h3 class="ov-changes-sub">Parts of your program it changed</h3><div class="ov-grid">${cards}</div>` : unplaced || taught ? "" : `<p class="ov-empty">It changed no charted part of your program${outside ? ", only the files below" : ""}.</p>`}
    ${taught ? `<h3 class="ov-changes-sub">Already taught, unchanged since</h3><div class="ov-grid">${taught}</div>` : ""}
    ${outside}
    ${named(unplaced ? (outside ? "Other changed files" : "Changed files") : outside ? "Other changed files in no part" : "Changed files in no part", strings(changes.outside).filter((f) => !shown.has(f)))}
    ${named("Deleted files", strings(changes.deleted))}
    ${renderMergeQuestion(changes, mergeLesson(changes, teach), merge)}
  </section>`;
}

const HOW_CHANGED = { new: "New function", changed: "Changed function", removed: "Removed function" };

/** The changed files in no part that the parser found something in (#9399): each one's new or changed functions at
 * file:line, then what changed in plain words with the parser's exact words folded under them (#9400). A lesson opened
 * for login code in a file no part owns still teaches it. "" when there are none. */
export function renderUncharted(uncharted, unplaced = false) {
  const items = list(uncharted).filter((u) => typeof u?.file === "string");
  if (!items.length) return "";
  const item = (u) => {
    const fns = list(u.functions).filter((f) => typeof f?.name === "string");
    const reasons = strings(u.reasons);
    const plain = strings(u.plain).filter(Boolean);
    const where = (f) => (Number.isInteger(f.line) ? `${u.file}:${f.line}` : u.file);
    // The plain reasons first; the parser's exact words fold under them (#9400).
    return `<div class="ov-uncharted">
      <p class="mono ov-path">${esc(u.file)}</p>
      ${fns.length ? `<ul class="ov-changes-files">${fns.map((f) => `<li>${esc(HOW_CHANGED[f.how] || "Function")} <span class="mono">${esc(f.name)}</span> at <span class="mono">${esc(where(f))}</span></li>`).join("")}</ul>` : ""}
      ${plain.length ? `<p class="ov-card-meta">What changed:</p><ul class="ov-changes-files">${plain.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
      ${reasons.length ? `<details class="ov-notice-list"><summary>Exact details</summary><ul class="ov-changes-files">${reasons.map((r) => `<li class="mono">${esc(r)}</li>`).join("")}</ul></details>` : ""}
    </div>`;
  };
  const title = unplaced ? "What it changed, file by file" : "What it changed outside the charted parts";
  return `<h3 class="ov-changes-sub">${esc(title)}</h3>${items.map(item).join("")}`;
}

/** The lesson whose question a merge asks (#9327): the first new part's own, the one its Practice your answer asks.
 * undefined when the merge changed no part that has a lesson, or only parts already taught (#9349). */
export function mergeLesson(changes, teach) {
  const lessons = list(teach?.lessons);
  for (const p of newParts(changes)) {
    const found = lessons.find((x) => x?.id === `${p?.kind}:${p?.language}:${p?.name}` && typeof x.question === "string");
    // A part charted before the merge is asked about what the merge changed in it (#9492), as the server worked it out,
    // with the names an answer to it can be credited with.
    if (found) return typeof p.question === "string" ? { ...found, question: p.question, facts: strings(p.names).map((name) => ({ name })) } : found;
  }
  return undefined;
}

// What reads as asking to be taught rather than an answer (#9492): such words open the part's lesson and are never graded.
const REQUEST = /^\s*(?:please\s+)?(?:teach me|explain|show me|tell me|walk me through|help me understand)\b/i;
const SHORT_QUESTION = 8; // words: a longer question is a hedged answer, and is graded

// Whether `text` names `name` as the teach-back check credits it (teacher._mentions): exactly, as a whole word, and only
// a name of 4 or more characters or one holding "_" or ".".
function namesIt(text, name) {
  if (name.length < 4 && !/[_.]/.test(name)) return false;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![\\w.])${escaped}(?![\\w])`).test(text);
}

// A question asked back opens with one of these; a hedged answer ("it no longer checks the old plan name?") does not.
const ASKING = /^\s*(?:how|what|why|where|which|who|when|is|are|does|do|did|can|could|would|should|will)\b/i;
// Being lost, said with or without a question mark.
const LOST = /^\s*(?:what is this|what's this|why is this here|i don'?t understand|i do not understand|i don'?t get it|help)\b/i;

/** Whether `text` typed in the answer box asks to be taught rather than answers: it starts with teach me, explain, show
 * me, tell me, walk me through or help me understand, or it is at most 8 words naming none of `factNames` (the names an
 * answer can be credited with) that is a question opening with a question word, or says the learner is lost ("what is
 * this", "I don't understand", "help"). Anything else is graded, a hedged "it starts the server?" too. */
export function isRequest(text, factNames = []) {
  if (REQUEST.test(text)) return true;
  if (text.trim().split(/\s+/).length > SHORT_QUESTION || strings(factNames).some((name) => namesIt(text, name))) return false;
  return LOST.test(text) || (/\?\s*$/.test(text) && ASKING.test(text));
}

const OUTCOME_TEXT = { answered: "Answered", skipped: "Skipped" };
export const LOGGED_NOTE = "Saved in the learning log on this computer; nothing left it.";

// The merge's one question, or how it went when it was already answered or skipped (read back from the log).
function renderMergeQuestion(changes, lesson, merge = {}) {
  const head = `<div class="ov-teach-head">${PENCIL_SVG}<h3>One question about this merge</h3></div>`;
  const wrap = (body, outcome = "") =>
    `<section class="ov-teacher ov-merge-question" aria-label="One question about this merge"${outcome ? ` data-outcome="${esc(outcome)}"` : ""}><div class="ov-teach-box">${head}${body}</div></section>`;
  if (typeof changes.asked?.error === "string") return wrap(`<p class="ov-error" role="alert">${esc(changes.asked.error)}</p>`);
  const asked = merge.asked || changes.asked;
  if (asked && Object.hasOwn(OUTCOME_TEXT, asked.outcome)) {
    return wrap(
      `<p class="ov-merge-q">“${esc(asked.question)}”</p>
      <p class="ov-merge-outcome" role="status"><strong>${OUTCOME_TEXT[asked.outcome]}</strong> <span class="ov-card-meta">${esc(LOGGED_NOTE)}</span></p>
      ${renderCheck(merge.check)}`,
      asked.outcome
    );
  }
  if (!lesson) return "";
  const status = merge.pending
    ? `<p class="ov-card-meta" role="status">${merge.pending === "answered" ? "Checking…" : "Saving…"}</p>`
    : merge.error
      ? `<p class="ov-error" role="alert">Not saved: ${esc(merge.error)}</p>`
      : "";
  return wrap(`<p class="ov-merge-q">“${esc(lesson.question)}”</p>
      <label for="ov-merge-answer">Answer in your own words, or skip it</label>
      <textarea id="ov-merge-answer" name="merge_answer" rows="3" maxlength="4000" placeholder="Write 1–2 sentences as if someone just asked you…">${esc(merge.text || "")}</textarea>
      <div class="ov-merge-actions">
        <button type="button" data-action="merge-answer" data-question="${esc(lesson.id)}">Check my answer</button>
        <button type="button" class="ov-skip" data-action="merge-skip" data-question="${esc(lesson.id)}">Skip</button>
      </div>
      ${status}`);
}

// One question opened: its chalkboard answer, dual-coded visual diagram, concept card, teacher cards, and marked code.
function renderQuestion(q, boxes, talk, mode = "vibe") {
  const ids = [...new Set(list(q.box_ids))].filter((id) => boxes[id]);
  const shownIds = ids.slice(0, CARDS_SHOWN);
  const more =
    ids.length > shownIds.length
      ? `<p class="ov-card-meta">Showing ${shownIds.length} of ${ids.length}. All ${ids.length} stay marked as you walk the components.</p>`
      : "";
  const cards = ids.length
    ? `<h3 class="ov-section-head">Where this is in your code</h3>${more}
       <div class="ov-fn-list">${shownIds.map((id) => renderFunctionCard(boxes[id], boxes, "", mode)).join("")}</div>`
    : `<p class="ov-empty">No function or class Meet Your Code read is part of this answer.</p>`;
  const answer = mode === "pro" ? q.pro_summary || q.vibe_summary : q.vibe_summary;
  const conceptHtml =
    mode === "pro"
      ? ""
      : `<div class="ov-concept-card">${questionIcon(q.id)}<p class="ov-concept"><strong>The idea:</strong> ${esc(q.concept)}</p></div>`;
  return `
    ${back(`<strong>${esc(QUESTIONS_TITLE)}</strong>`)}
    <figure class="ov-board">
      <p class="ov-board-eyebrow">When someone asks you:</p>
      <h2>“${esc(q.question)}”</h2>
      <span class="ov-board-tag">${mode === "pro" ? "Pro summary" : "What your code does"}</span>
      ${renderChalkAnswer(answer, mode)}
    </figure>
    ${renderQuestionVisual(q)}
    ${conceptHtml}
    ${renderTeacher(q, talk, mode, answer)}
    ${cards}
  `;
}

// Dispatch the main column view according to the current navigation `state`.
function renderMain(data, state, teach, talk, changes = undefined) {
  const question = state.question && list(teach?.questions).find((q) => q?.id === state.question);
  if (question) return renderQuestion(question, data?.boxes && typeof data.boxes === "object" ? data.boxes : {}, talk?.[question.id], state.mode);
  const found = sections(data);
  const section = found.find((s) => s.key === state.section);
  if (!section) return `<p class="ov-empty">No components were charted.</p>`;
  const info = section.info;
  const boxes = data?.boxes && typeof data.boxes === "object" ? data.boxes : {};
  const comp = state.component && list(info.components).find((c) => c.name === state.component);
  if (comp && state.pair) {
    const talked = talk?.[lessonId(state)] || {};
    const pair = talked.pair;
    // The boxes each claim is tied to, as cards: the walks' steps, where they meet, the functions called there.
    const ids = [...new Set(list(pair?.box_ids))].filter((id) => boxes[id]);
    const cards = ids.length
      ? `<h3 class="ov-section-head">Where this is in your code</h3>
         <div class="ov-fn-list">${ids.map((id) => renderFunctionCard(boxes[id], boxes, "", state.mode)).join("")}</div>`
      : "";
    return `${back(`${esc(comp.name)} / <strong>with ${esc(pairName(state.pair))}</strong>`)}${renderPairLesson(pair, talked, state.mode)}${pair?.id ? cards : ""}`;
  }
  // Only components with a lesson in the packet can be paired: the pair is built from the packet. One of
  // another language can be picked too; its lesson says plainly that no parsed path joins them.
  const language = LANGUAGES[state.section];
  const others = list(teach?.lessons)
    .filter((x) => x?.kind === "component" && typeof x.name === "string" && !(x.language === language && x.name === state.component))
    .map((x) => ({ value: `${x.language}:${x.name}`, label: x.language === language ? x.name : `${x.name} (${LANGUAGE_LABELS[x.language] || x.language})` }));
  const lesson = renderComponentLesson(findLesson(teach, state), talk?.[lessonId(state)], state.mode, others);
  if (comp) return renderComponent(comp, boxes, state, lesson);
  const shared = state.shared && list(info.shared).find((s) => (s.file || s.name) === state.shared);
  if (shared) return renderShared(shared, boxes, state.mode, lesson);
  const changed = changedParts(changes);
  if (!state.tab) return renderGroups(found, section, changed);
  const tabs = `${back(`<strong>${esc(tabLabel(state.tab))}</strong>`)}${renderTabs(found, section, state)}`;
  if (state.tab === "shared") {
    const hit = (s) => changed.has(`shared:${language}:${s.file || s.name}`);
    const items = list(info.shared).slice().sort((a, b) => hit(b) - hit(a));
    const body = items.length
      ? `<div class="ov-grid">${items
          .map(
            (s) => `
              <button type="button" class="${hit(s) ? "ov-card ov-changed" : "ov-card"}" data-action="open-shared" data-shared="${esc(s.file || s.name)}">
                <div class="ov-card-head">
                  <span class="ov-card-title mono">${esc(s.name)}</span>
                  ${hit(s) ? `<span class="ov-changed-badge">changed</span>` : ""}
                  <span class="ov-kind-badge ov-kind-shared">shared</span>
                </div>
                <div class="ov-card-meta">${esc(plural(list(s.members).length, "helper", "helpers"))}</div>
                <div class="ov-card-meta">Used by: ${esc(list(s.used_by).join(", "))}</div>
              </button>
            `
          )
          .join("")}</div>`
      : `<p class="ov-empty">No helpers shared across multiple components.</p>`;
    return `${tabs}${body}`;
  }
  if (state.tab === "no_path_found") return `${tabs}${renderNoPath(info, boxes, state.mode)}`;
  const isChanged = (name) => changed.has(`component:${language}:${name}`);
  return `${tabs}${renderGroup(info, boxes, String(state.tab).replace(/^group:/, ""), isChanged)}`;
}

/** Build the default top-level navigation state for `data` (selecting the first available language section). */
export function initialState(data, section = sections(data)[0]?.key ?? null) {
  return { section, tab: null, component: null, shared: null, pair: null, file: null, question: null, mode: "vibe" };
}

// #9352: three ways to ask for teaching on the local page: from where I left off, the whole app, or one part.
export const TEACH_TITLE = "Teach me";
export const STALE_PAGE = "This page shows older code than the folder has now: reload it to go on.";
export const NOTHING_NEW = "Nothing new to teach: you have seen every part, and none has changed since.";
const TOUR_NAMES = { left: "From where you left off", all: "The whole app" };
const TOUR_DONE = {
  left: "That was everything new. Next time, From where I left off starts at whatever has changed.",
  all: "That was every part of the app.",
};

/** The lesson ids in the order "the whole app" walks them: the packet's own (Python, then JavaScript; each language's
 * components, then its shared helper files), leaving out any the page has no part for. */
export function lessonOrder(teach, data) {
  return list(teach?.lessons)
    .map((x) => x?.id)
    .filter((id) => typeof id === "string" && lessonState(data, id));
}

/** The lesson ids "from where I left off" walks: all but the parts `/taught.json` says are taught and unchanged since. */
export function leftOffOrder(teach, data, parts) {
  return lessonOrder(teach, data).filter((id) => !parts?.[id]);
}

/** The page state that opens lesson `id` ("<kind>:<language>:<name>") in `mode`, or null when the page has no such part. */
export function lessonState(data, id, mode = "vibe") {
  const [, kind, language, name] = String(id).match(/^(component|shared):([a-z]+):(.+)$/) || [];
  const section = sections(data).find((s) => s.key === SECTION_OF[language]);
  if (!section) return null;
  const found =
    kind === "shared"
      ? list(section.info.shared).some((s) => (s.file || s.name) === name)
      : list(section.info.components).some((c) => c.name === name);
  if (!found) return null;
  return { ...initialState(data, section.key), mode, ...(kind === "shared" ? { shared: name } : { component: name }) };
}

// A lesson's name as a person reads it: the part's own name, with its language when the app has two.
function partLabel(teach, id) {
  const lesson = list(teach?.lessons).find((x) => x?.id === id);
  const language = String(id).split(":")[1];
  const both = new Set(list(teach?.lessons).map((x) => x?.language)).size > 1;
  return `${lesson?.name ?? String(id).split(":").slice(2).join(":")}${both ? ` (${LANGUAGE_LABELS[language] || language})` : ""}`;
}

/** The three ways to ask for teaching (#9352), at the top of the first screen: "From where I left off" only where this
 * computer keeps a record of what was taught, and a plain list of parts when "One part" is open. */
export function renderTeachMe(teaching, teach, data) {
  const ids = lessonOrder(teach, data);
  if (!teaching || !ids.length) return "";
  const card = (action, title, meta, extra = "") =>
    `<button type="button" class="ov-card${extra}" data-action="${action}"${action === "teach-pick" ? ` aria-expanded="${Boolean(teaching.picking)}"` : ""}>
        <div class="ov-card-head"><span class="ov-card-title">${esc(title)}</span></div>
        <div class="ov-card-meta">${esc(meta)}</div>
      </button>`;
  let leftMeta = "Starts at the first part that is new, or changed since you last saw it.";
  if (teaching.parts) {
    const next = leftOffOrder(teach, data, teaching.parts)[0];
    leftMeta = next ? `Starts at ${partLabel(teach, next)}, the first part that is new or changed since you saw it.` : NOTHING_NEW;
  }
  const cards = [
    teaching.leftOff ? card("teach-left-off", "From where I left off", leftMeta, " ov-teach-first") : "",
    card("teach-all", "The whole app", `Every part, one at a time, in order: ${plural(ids.length, "part", "parts")}.`),
    card("teach-pick", "One part", "Pick a part and see its lesson."),
  ].join("");
  const status = teaching.pending
    ? `<p class="ov-card-meta" role="status">Checking what you have seen…</p>`
    : teaching.error
      ? `<p class="ov-error" role="alert">${esc(teaching.error)}</p>`
      : teaching.said
        ? `<p class="ov-card-meta" role="status">${esc(teaching.said)}</p>`
        : "";
  const picker = teaching.picking
    ? `<h3 class="ov-changes-sub">Which part?</h3><div class="ov-grid">${ids
        .map((id) => {
          const shared = id.startsWith("shared:");
          return `<button type="button" class="ov-card" data-action="teach-open" data-part="${esc(id)}">
              <div class="ov-card-head"><span class="ov-card-title${shared ? " mono" : ""}">${esc(partLabel(teach, id))}</span>${
                shared ? `<span class="ov-kind-badge ov-kind-shared">shared</span>` : ""
              }${teaching.parts?.[id] ? `<span class="ov-taught-badge">seen</span>` : ""}</div>
            </button>`;
        })
        .join("")}</div>`
    : "";
  return `<section class="ov-teach-me" aria-label="${esc(TEACH_TITLE)}">
    <h2 class="ov-section-head">${esc(TEACH_TITLE)}</h2>
    <div class="ov-grid">${cards}</div>
    ${status}
    ${picker}
  </section>`;
}

/** The bar over a walk through the lessons (#9352): which walk, which part of how many, Next and Stop. */
export function renderTour(teaching, teach) {
  const tour = teaching?.tour;
  const noted = teaching?.noteError
    ? `<p class="ov-error" role="alert">Could not note that you saw this lesson, so it may be taught again: ${esc(teaching.noteError)}</p>`
    : "";
  if (!tour) return noted;
  const last = tour.at >= tour.ids.length - 1;
  return `<div class="ov-tour" role="region" aria-label="${esc(TOUR_NAMES[tour.mode])}">
      <span class="ov-tour-where">${esc(TOUR_NAMES[tour.mode])}: part ${tour.at + 1} of ${tour.ids.length}, ${esc(partLabel(teach, tour.ids[tour.at]))}</span>
      <button type="button" data-action="tour-next">${last ? "Done" : "Next part &rarr;"}</button>
      <button type="button" class="ov-skip" data-action="tour-stop">Stop</button>
    </div>${noted}`;
}

export const LEARNING_TITLE = "Am I learning?";
// #9398: a plain jump down to the panel at the foot of the page, so the page never scrolls or focuses on its own.
const settingsLink = (cls) => `<a class="${cls} ov-settings-link" href="#lesson-settings">${esc(SETTINGS_TITLE)}</a>`;
export const NO_LESSONS = "No lessons yet: they start after your next merge.";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// Validated with the dataviz palette checker (CVD and normal-vision separation); the table carries every number.
const OUTCOME_FILL = { answered: "#2f5fb3", skipped: "#d9a62e" };
const COACH_FILL = { named: "#3f9a6b", missed: "#d9a62e" };

const count = (value) => (Number.isInteger(value) && value >= 0 ? value : 0);

// "Nov 30" for the week starting "2026-11-30", or the text as sent when it is not a date.
function weekLabel(week) {
  const m = /^\d{4}-(\d\d)-(\d\d)$/.exec(String(week));
  return m && MONTHS[Number(m[1]) - 1] ? `${MONTHS[Number(m[1]) - 1]} ${Number(m[2])}` : String(week ?? "");
}

// One stacked bar per week: `rows` as [label, [[key, value, title], ...], top label], scaled to the tallest.
function stackedBars(rows, fills, aria) {
  const step = 56;
  const width = Math.max(240, 24 + rows.length * step);
  const plot = 120;
  const top = 18;
  const max = Math.max(...rows.map(([, segs]) => segs.reduce((n, [, v]) => n + v, 0)), 0) || 1;
  const bars = rows
    .map(([label, segs, total], i) => {
      const x = 20 + i * step;
      let y = top + plot;
      const rects = segs
        .filter(([, v]) => v > 0)
        .map(([key, v, title]) => {
          const h = Math.max(2, (v / max) * plot - 2); // a 2px gap between stacked segments
          y -= h + 2;
          return `<rect x="${x}" y="${y.toFixed(1)}" width="28" height="${h.toFixed(1)}" rx="3" fill="${fills[key]}"><title>${esc(title)}</title></rect>`;
        })
        .join("");
      return `${rects}<text x="${x + 14}" y="${(y - 5).toFixed(1)}" text-anchor="middle" class="ov-chart-num">${esc(total)}</text>
        <text x="${x + 14}" y="${top + plot + 16}" text-anchor="middle" class="ov-chart-label">${esc(label)}</text>`;
    })
    .join("");
  return `<svg class="ov-chart" viewBox="0 0 ${width} ${top + plot + 24}" width="${width}" role="img" aria-label="${esc(aria)}">
    <line x1="12" x2="${width - 4}" y1="${top + plot}" y2="${top + plot}" class="ov-chart-axis"/>${bars}</svg>`;
}

function legend(fills, labels) {
  return `<div class="ov-chart-legend">${Object.keys(fills)
    .map((key) => `<span><i style="background:${fills[key]}"></i>${esc(labels[key])}</span>`)
    .join("")}</div>`;
}

const perAnswer = (n, coached) => (coached ? Math.round((n / coached) * 10) / 10 : 0);

/** The "Am I learning?" view (#9328) from `/learning.json`: this project's lessons per week, answered vs skipped,
 * the facts named and missed per answered lesson, the parts never asked about, and the total across projects. */
export function renderLearning(found) {
  const head = `<div class="ov-breadcrumb"><button type="button" class="ov-back-btn" data-action="close-learning">&larr; Back</button></div>
    <h2 class="ov-section-head">${esc(LEARNING_TITLE)}</h2>
    <p class="ov-card-meta">From the learning log on this computer: one line per merge question, answered or skipped. Nothing leaves this computer.</p>
    <p class="ov-card-meta ov-settings-link-row">To change when lessons come, or turn them off: ${settingsLink("")}.</p>`;
  const wrap = (body) => `<section class="ov-learning" aria-label="${esc(LEARNING_TITLE)}">${head}${body}</section>`;
  if (!found || found.pending) return wrap(`<p class="ov-card-meta" role="status">Reading the log…</p>`);
  if (found.error) return wrap(`<p class="ov-error" role="alert">Could not show it: ${esc(found.error)}</p>`);
  const weeks = list(found.weeks).filter((w) => w && typeof w === "object");
  const shown = count(found.shown);
  const answered = weeks.reduce((n, w) => n + count(w.answered), 0);
  const skipped = weeks.reduce((n, w) => n + count(w.skipped), 0);
  const project = typeof found.repo === "string" ? ` <span class="mono ov-path">${esc(found.repo)}</span>` : "";
  let body;
  if (!shown) {
    body = `<p class="ov-empty">${esc(NO_LESSONS)}</p>`;
  } else {
    const label = (w) => weekLabel(w.week);
    const lessons = stackedBars(
      weeks.map((w) => [label(w), [
        ["answered", count(w.answered), `Week of ${label(w)}: ${count(w.answered)} answered`],
        ["skipped", count(w.skipped), `Week of ${label(w)}: ${count(w.skipped)} skipped`],
      ], count(w.shown)]),
      OUTCOME_FILL,
      "Lessons per week, answered and skipped"
    );
    const coached = weeks.filter((w) => count(w.coached));
    const coaching = coached.length
      ? stackedBars(
          coached.map((w) => {
            const c = count(w.coached);
            const seg = (key) => [key, perAnswer(count(w[key]), c), `Week of ${label(w)}: ${perAnswer(count(w[key]), c)} ${key} per answer (${plural(c, "answer", "answers")})`];
            return [label(w), [seg("named"), seg("missed")], perAnswer(count(w.named), c)];
          }),
          COACH_FILL,
          "Facts named and missed per answered lesson, by week"
        ) + legend(COACH_FILL, { named: "Named", missed: "Missed" })
      : `<p class="ov-card-meta">No coached answers yet: skipped questions have no coaching.</p>`;
    const rows = weeks
      .map((w) => {
        const c = count(w.coached);
        const cell = (key) => (c ? perAnswer(count(w[key]), c) : "–");
        return `<tr><th scope="row">${esc(label(w))}</th><td>${count(w.shown)}</td><td>${count(w.answered)}</td><td>${count(w.skipped)}</td><td>${cell("named")}</td><td>${cell("missed")}</td></tr>`;
      })
      .join("");
    body = `<p class="ov-learning-total"><strong>${esc(plural(shown, "lesson", "lessons"))}</strong> in this project: ${answered} answered, ${skipped} skipped.</p>
      <h3 class="ov-changes-sub">Lessons per week</h3>${lessons}${legend(OUTCOME_FILL, { answered: "Answered", skipped: "Skipped" })}
      <h3 class="ov-changes-sub">Coaching on your answers</h3>
      <p class="ov-card-meta">Facts from the code your answer named and missed, per answered lesson. The offline check counts them; it does not judge right or wrong. The number over each bar is facts named.</p>${coaching}
      <div class="ov-table-wrap"><table class="ov-learning-table"><caption>Each week, starting Monday</caption>
        <thead><tr><th scope="col">Week of</th><th scope="col">Shown</th><th scope="col">Answered</th><th scope="col">Skipped</th><th scope="col">Named per answer</th><th scope="col">Missed per answer</th></tr></thead>
        <tbody>${rows}</tbody></table></div>`;
  }
  const never = list(found.never_asked).filter((p) => typeof p?.name === "string");
  const both = new Set(never.map((p) => p.language)).size > 1;
  const neverHtml = never.length
    ? `<ul class="ov-changes-files">${never
        .map((p) => `<li><span${p.kind === "shared" ? ' class="mono"' : ""}>${esc(p.name)}</span>${
          p.kind === "shared" ? ` <span class="ov-kind-badge ov-kind-shared">shared</span>` : ""
        }${both ? ` <span class="ov-card-meta">(${esc(LANGUAGE_LABELS[p.language] || p.language)})</span>` : ""}</li>`)
        .join("")}</ul>`
    : `<p class="ov-card-meta">Every part has been asked about at least once.</p>`;
  const all = found.all_repos && typeof found.all_repos === "object" ? found.all_repos : {};
  const passed = count(found.passed_over);
  return wrap(`${body}
    <h3 class="ov-changes-sub">Parts never asked about (${never.length} of ${count(found.parts)})</h3>${neverHtml}
    <p class="ov-card-meta">This project:${project || " not a git repository, so no lessons are logged for it"}.</p>
    <p class="ov-card-meta">Across all your projects: ${esc(plural(count(all.shown), "lesson", "lessons"))}, ${count(all.answered)} answered, in ${esc(plural(count(all.repos), "project", "projects"))}.</p>
    ${passed ? `<p class="ov-card-meta">${esc(plural(passed, "line", "lines"))} in the log could not be read and ${passed === 1 ? "was" : "were"} left out.</p>` : ""}`);
}

/** Render the full project overview HTML (header, main drill-down view, questions rail, and packages sidebar).
 * `learning` is undefined where there is no learning log (/try/), else the "Am I learning?" view's state;
 * `teaching` is undefined where teaching is not asked for on the page (/try/), else its state (#9352). */
export function renderOverview(data, state = initialState(data), teach = undefined, lit = new Set(), talk = {}, changes = undefined, merge = {}, learning = undefined, teaching = undefined) {
  if (learning?.open) return `${renderHeader(data, true)}${renderLearning(learning.found)}`;
  const marked = new Set([...lit].map((id) => esc(id)));
  // The merge's lesson leads the first screen, above the questions at every width (#9326).
  const home = !state?.question && !state?.component && !state?.shared && !state?.tab;
  const questionsHtml = renderQuestions(teach, state);
  const layoutAttrs = [
    questionsHtml ? "" : ' data-no-questions="true"',
    state?.question ? ' data-question-open="true"' : "",
  ].join("");
  return light(`
    ${renderHeader(data, learning !== undefined)}
    ${home ? renderChanges(changes, data, teach, merge) : ""}
    <div class="ov-layout"${layoutAttrs}>
      <main class="ov-main">${renderTour(teaching, teach)}${home ? renderTeachMe(teaching, teach, data) : ""}${renderMain(data, state, teach, talk, changes)}</main>
      ${questionsHtml}
      ${renderPackages(data?.packages, data?.packages_unreadable, data?.packages_read, data?.packages_not_read)}
    </div>
  `, marked);
}

// Mark the function cards whose (escaped) box id is in `marked`, wherever they are drawn.
function light(html, marked) {
  if (!marked.size) return html;
  return html.replace(/class="ov-fn-card" data-box-id="([^"]*)"/g, (whole, id) =>
    marked.has(id) ? `class="ov-fn-card ov-lit" data-box-id="${id}"` : whole
  );
}

/** The box ids a chosen question points at, to light up wherever their cards are drawn. */
export function litBoxes(teach, state) {
  const q = state.question && list(teach?.questions).find((item) => item?.id === state.question);
  return new Set(list(q?.box_ids));
}

/** POST one teacher request; resolves to its JSON, or {error} with the server's reason. */
export function postTeacher(body) {
  return postJson("/teacher", body);
}

/** POST that the lesson `{from, to}` was shown (#9349), so the server notes the parts it taught as new. */
export function postTaught(body) {
  return postJson("/taught", body);
}

/** POST that part `id`'s lesson was shown on a page drawn from commit `at` (#9352), so "From where I left off" moves
 * past it; a server now on other code refuses it. */
export function postNote(id, at) {
  return postJson("/taught", { part: id, at });
}

/** POST a merge question's answer or skip to the learning log (#9327); a refusal keeps the server's other fields. */
export function postLessonLog(body) {
  return postJson("/lesson-log", body);
}

async function postJson(path, body) {
  try {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const said = await response.json().catch(() => null);
    if (!response.ok) {
      const why = typeof said?.error === "string" && said.error ? said.error : `Server returned HTTP ${response.status}`;
      return { ...(said && typeof said === "object" ? said : {}), error: why };
    }
    return said && typeof said === "object" ? said : { error: "the server sent no answer" };
  } catch (err) {
    return { error: String(err?.message || err) };
  }
}

/** Mount the interactive overview page into DOM element `root` and wire click navigation over `data`.
 * `asked` turns on asking for teaching on the page (#9352): {} for the whole app and one part, plus, where this
 * computer keeps a record of what was taught, `progress()` (a fresh /taught.json), `note(id)` (a lesson seen), and
 * `parts` and `at` (/taught.json as the page loaded) or `error` (why it could not be read) for "From where I left off". */
export function createApp(root, data, teach = undefined, post = postTeacher, modes = modeStore, changes = undefined, postLog = postLessonLog, learn = undefined, asked = undefined) {
  let state = { ...initialState(data), mode: modes.get() };
  let lit = new Set(); // stays lit after Back, so the boxes are still marked while walking the components
  const talk = {}; // per question: chosen style, typed text, latest lesson and check

  let shown = null; // the question or component lesson whose form is on the page now
  let merge = {}; // the merge's one question (#9327): typed text, pending, error, then how it went
  // The "Am I learning?" view (#9328): undefined without a log to read (/try/), else whether it is open and what it read.
  let learning = learn ? {} : undefined;
  // Teaching asked for on the page (#9352): the record as last read, a walk through the lessons, the part picker.
  let teaching = asked
    ? { leftOff: Boolean(asked.progress), parts: asked.parts, error: asked.error && `Could not tell where you left off: ${asked.error}` }
    : undefined;
  const noted = new Set(); // lessons this page has noted as seen (or tried to), so each is sent once
  let asking = 0; // bumped by every click, so a "From where I left off" answer that comes after another click is dropped
  let waiting = false; // a hidden tab waits to be looked at before noting the lesson on show
  const doc = globalThis.document;

  const field = (name) => root.querySelector?.(`[name="${name}"]`)?.value;

  // Keep what the user typed before the page is rebuilt, so no redraw loses it.
  function save() {
    const typed = field("merge_answer");
    if (typed !== undefined) merge = { ...merge, text: typed };
    if (!shown) return;
    const text = field("teach_back");
    if (text !== undefined) talk[shown] = { ...talk[shown], text };
  }

  function draw() {
    save();
    root.innerHTML = renderOverview(data, state, teach, lit, talk, changes, merge, learning, teaching);
    shown = state.question || lessonId(state);
    noteSeen();
  }

  // A part's lesson on show is noted as taught (#9352), however it was opened, so "From where I left off" moves on:
  // only while it is drawn on this page (not under "Am I learning?", not after a newer lesson replaced the page) and
  // the tab is looked at. One that fails is said on the page and not sent again from it.
  async function noteSeen() {
    const id = !learning?.open && !state.pair && findLesson(teach, state)?.id;
    if (!id || !asked?.note || noted.has(id) || root.isConnected === false) return;
    if (doc?.hidden) {
      if (waiting) return;
      waiting = true;
      const seen = () => {
        if (doc.hidden) return;
        doc.removeEventListener("visibilitychange", seen);
        waiting = false;
        noteSeen(); // whatever lesson is on show by then
      };
      doc.addEventListener("visibilitychange", seen);
      return;
    }
    noted.add(id);
    const reply = await asked.note(id);
    if (reply?.error) teaching = { ...teaching, noteError: reply.error };
    else teaching = { ...teaching, parts: { ...teaching.parts, [id]: teaching.parts?.[id] || { at: "now" } } };
    draw();
  }

  // Open the walk's part `at`, or end the walk after its last part and say so on the first screen.
  function walkTo(at) {
    const tour = teaching.tour;
    if (at >= tour.ids.length) {
      teaching = { ...teaching, tour: null, said: TOUR_DONE[tour.mode] };
      state = { ...initialState(data), mode: state.mode };
    } else {
      teaching = { ...teaching, tour: { ...tour, at }, said: null, error: null, picking: false };
      state = lessonState(data, tour.ids[at], state.mode) || state;
    }
    draw();
    root.scrollIntoView?.({ block: "start" });
  }

  function startWalk(mode, ids) {
    teaching = { ...teaching, tour: { mode, ids, at: 0 } };
    walkTo(0);
  }

  // "From where I left off": read the record afresh, then walk every part not taught and unchanged since.
  async function leftOff() {
    const mine = asking;
    teaching = { ...teaching, pending: true, said: null, error: null };
    draw();
    const found = await asked.progress();
    if (mine !== asking || root.isConnected === false) return; // another click came first, or a newer lesson replaced the page
    teaching = { ...teaching, pending: false };
    if (found?.error || !found?.parts) {
      teaching.error = `Could not tell where you left off: ${found?.error || "the server sent no answer"}`;
      draw();
      return;
    }
    if (found.at !== asked.at) {
      teaching.error = STALE_PAGE;
      draw();
      return;
    }
    teaching.parts = found.parts;
    const ids = leftOffOrder(teach, data, found.parts);
    if (ids.length) return startWalk("left", ids);
    teaching.said = NOTHING_NEW;
    draw();
  }

  // Send one teacher request for question `qid` and draw its answer into `key` when it comes back.
  // A second click while one is out is ignored, so no reply is ever dropped.
  async function ask(qid, key, body, onReply = null) {
    save();
    if (talk[qid]?.[key]?.pending) return;
    talk[qid] = { ...talk[qid], [key]: { pending: true } };
    draw();
    const reply = await post({ question_id: qid, ...body });
    const extra = !reply?.error && onReply ? onReply(reply) : {};
    talk[qid] = { ...talk[qid], ...extra, [key]: reply };
    draw();
  }

  // Log the merge question's answer or skip once; the server coaches an answer and says how it went.
  async function logMerge(qid, body) {
    save();
    if (merge.pending || merge.asked) return;
    merge = { ...merge, pending: body.outcome, error: null };
    draw();
    // The question shown goes with it, so the log holds what was asked; the server checks it is one it would ask.
    const question = mergeLesson(changes, teach)?.question;
    const reply = await postLog({ from: changes?.from, to: changes?.to, question_id: qid, question, ...body });
    // Answered or skipped now, or already (a 409 says how): either way the question is done.
    merge = reply?.asked
      ? { asked: reply.asked, check: reply.check }
      : { ...merge, pending: null, error: reply?.error || "the server sent no answer" };
    draw();
  }

  root.addEventListener("click", (event) => {
    const target = event.target?.closest?.("[data-action]");
    if (!target) return;
    const action = target.getAttribute("data-action");
    const value = (name) => target.getAttribute(name);
    asking += 1;
    if (teaching?.pending) teaching = { ...teaching, pending: false };
    if (action === "explain") {
      const qid = value("data-question");
      const cur = talk[qid] || {};
      const turn = cur.turn ?? 0;
      const style = ANGLES[turn % ANGLES.length];
      const avoid = strings(cur.seen);
      ask(qid, "lesson", { action: "explain", style, ...(avoid.length ? { avoid } : {}) }, (reply) => ({
        turn: turn + 1,
        seen: [...new Set([...avoid, reply.lesson, ...(reply.source === "model" ? [reply.analogy] : [])].filter((s) => typeof s === "string" && s.trim()))].slice(-12),
      }));
      return;
    }
    if (action === "pair") {
      // The pair's lesson is built from parsed facts by the teacher endpoint; a failed one is asked again.
      const other = field("pair_with");
      if (!other || !state.component) return;
      state = { ...state, pair: other };
      const pid = lessonId(state);
      if (talk[pid]?.pair && !talk[pid].pair.error) draw();
      else ask(pid, "pair", { action: "pair" });
      return;
    }
    if (action === "teach-back") {
      const text = (field("teach_back") || "").trim();
      if (!text) {
        const qid = value("data-question");
        save();
        talk[qid] = { ...talk[qid], check: { error: "write your explanation first" } };
        draw();
        return;
      }
      ask(value("data-question"), "check", { action: "teach_back", student_text: text });
      return;
    }
    if (action === "open-learning" && learning && !learning.open) {
      // Read afresh each time, so a merge question answered in this tab is counted.
      learning = { open: true, found: { pending: true } };
      draw();
      learn().then((found) => {
        if (learning?.open) learning = { open: true, found };
        draw();
      });
      root.scrollIntoView?.({ block: "start" });
      return;
    }
    if (action === "close-learning") {
      learning = {};
      draw();
      return;
    }
    if (teaching && action === "teach-left-off" && asked.progress) {
      leftOff();
      return;
    }
    if (teaching && action === "teach-all") {
      startWalk("all", lessonOrder(teach, data));
      return;
    }
    if (teaching && action === "teach-pick") {
      teaching = { ...teaching, picking: !teaching.picking, said: null, error: null };
      draw();
      return;
    }
    if (teaching && action === "teach-open") {
      const opened = lessonState(data, value("data-part"), state.mode);
      if (!opened) return;
      teaching = { ...teaching, tour: null, picking: false };
      state = opened;
      draw();
      root.scrollIntoView?.({ block: "start" });
      return;
    }
    if (teaching?.tour && action === "tour-next") {
      walkTo(teaching.tour.at + 1);
      return;
    }
    if (teaching?.tour && action === "tour-stop") {
      teaching = { ...teaching, tour: null };
      draw();
      return;
    }
    if (action === "merge-skip") {
      logMerge(value("data-question"), { outcome: "skipped" });
      return;
    }
    if (action === "merge-answer") {
      const text = (field("merge_answer") || "").trim();
      if (!text) {
        save();
        merge = { ...merge, error: "write your answer first, or skip it" };
        draw();
        return;
      }
      const current = mergeLesson(changes, teach);
      if (isRequest(text, list(current?.facts).map((f) => f?.name))) {
        // Asked to be taught: open the part's lesson walk instead; nothing is logged, and the question waits on the first screen.
        const opened = lessonState(data, value("data-question"), state.mode);
        if (!opened) {
          save();
          merge = { ...merge, error: "that reads as a question, not an answer: answer in your own words, or skip it" };
          draw();
          return;
        }
        save(); // the words stay in the box for when the learner comes back to answer
        merge = { ...merge, error: null };
        if (teaching) teaching = { ...teaching, tour: null, picking: false };
        state = opened;
        draw();
        (root.querySelector?.(".ov-walk") || root).scrollIntoView?.({ block: "start" }); // straight to the step-by-step walk
        return;
      }
      logMerge(value("data-question"), { outcome: "answered", answer: text });
      return;
    }
    if (action === "set-mode") {
      const mode = value("data-mode") === "pro" ? "pro" : "vibe";
      modes.set(mode);
      state = { ...state, mode };
    } else if (action === "select-question") {
      state = { ...state, question: value("data-question") };
      lit = litBoxes(teach, state);
      draw();
      root.scrollIntoView?.({ block: "start" });
      return;
    } else if (action === "select-section") {
      state = { ...initialState(data, value("data-section")), mode: state.mode };
    } else if (action === "select-tab") {
      state = { ...state, tab: value("data-tab"), component: null, shared: null, pair: null, file: null, question: null };
    } else if (action === "open-component") {
      state = { ...state, component: value("data-component"), shared: null, pair: null, file: null, question: null };
    } else if (action === "open-changed") {
      // A part the merge changed, from the list at the top: its own language, then its lesson.
      const name = value("data-name");
      const opened = value("data-kind") === "shared" ? { shared: name } : { component: name };
      state = { ...initialState(data, value("data-section")), mode: state.mode, ...opened };
    } else if (action === "open-shared") {
      state = { ...state, shared: value("data-shared"), component: null, pair: null, file: null, question: null };
    } else if (action === "open-file") {
      state = { ...state, file: value("data-file"), pair: null, question: null };
    } else if (action === "back") {
      // One level up: question -> where you were; file -> component -> group -> the groups.
      if (state.question) state = { ...state, question: null };
      else if (state.file) state = { ...state, file: null };
      else if (state.pair) state = { ...state, pair: null };
      else if (state.component || state.shared) state = { ...state, component: null, shared: null };
      else state = { ...state, tab: null };
    } else {
      return;
    }
    draw();
  });

  draw();
  return draw;
}

/** Note the lesson on show as taught (#9349) once it is in view: now, or when a hidden tab is next looked at, unless
 * a newer lesson has replaced it by then (`root` left the page). A failed note is said on the page, via `redraw`. */
export function noteTaught(root, changes, redraw, post = postTaught, doc = globalThis.document) {
  const note = async () => {
    if (root.isConnected === false) return;
    const reply = await post({ from: changes.from, to: changes.to, ...(changes.review ? { review: changes.review } : {}) });
    if (reply?.error) {
      changes.recorded = reply;
      redraw();
    }
  };
  if (!doc?.hidden) return note();
  const seen = () => {
    if (doc.hidden) return;
    doc.removeEventListener("visibilitychange", seen);
    note();
  };
  doc.addEventListener("visibilitychange", seen);
}

// The header naming the commit the overview and its lessons were drawn from (#9352), or null.
const drawnAt = (response) => response.headers?.get?.("X-Meet-Your-Code-At") || null;

// {teach, at}: the questions packet, undefined when this server has none (404), or {error} when loading it failed,
// and the commit it was drawn from.
async function loadTeach() {
  try {
    const response = await fetch("/teach.json", { cache: "no-store" });
    if (response.status === 404) return { teach: undefined, at: null };
    if (!response.ok) return { teach: { error: `Server returned HTTP ${response.status}` }, at: null };
    return { teach: await response.json(), at: drawnAt(response) };
  } catch (err) {
    return { teach: { error: String(err?.message || err) }, at: null };
  }
}

/** What the merge in the address (`?from=SHA&to=SHA`, as the post-merge hook opens it) changed:
 * undefined without both, or {error} when the server could not say (#9326). */
export async function loadChanges(search, fetchFn = fetch) {
  const query = new URLSearchParams(search || "");
  const from = query.get("from");
  const to = query.get("to");
  if (!from || !to) return undefined;
  return getJson(`/changes.json?${lessonSearch({ from, to, review: query.get("review") })}`, fetchFn);
}

// The query of a lesson's range, and of a scheduled session's kind when it is one (#9351).
function lessonSearch({ from, to, review }) {
  return new URLSearchParams({ from, to, ...(review ? { review } : {}) });
}

/** The "Am I learning?" view's facts from `/learning.json` (#9328), or {error} with the server's reason. */
export function loadLearning(fetchFn = fetch) {
  return getJson("/learning.json", fetchFn);
}

/** Which parts are taught and unchanged since, from `/taught.json` (#9352): {parts}, undefined where this computer
 * keeps no record for the folder (404: not a git repository), or {error} with the server's reason. */
export function loadProgress(fetchFn = fetch) {
  return getJson("/taught.json", fetchFn, true);
}

// GET `path` as JSON: its object, or {error} with the server's reason; undefined for a 404 when `optional`.
async function getJson(path, fetchFn, optional = false) {
  try {
    const response = await fetchFn(path, { cache: "no-store" });
    if (optional && response.status === 404) return undefined;
    const said = await response.json().catch(() => null);
    if (!response.ok) return { error: typeof said?.error === "string" && said.error ? said.error : `Server returned HTTP ${response.status}` };
    return said && typeof said === "object" ? said : { error: "the server sent no answer" };
  } catch (err) {
    return { error: String(err?.message || err) };
  }
}

/** Fetch `/overview.json` from the local server and mount the overview app into `root` for the range in `search`.
 * Resolves to `{ root, ok }`: the element it drew into, and whether everything the page asked for came back.
 * A redraw replaces `root` with an empty copy, so no click is handled twice. */
export async function boot(root, search = globalThis.location?.search) {
  if (root.dataset?.mounted) {
    const fresh = root.cloneNode(false);
    root.replaceWith(fresh);
    root = fresh;
  }
  if (root.dataset) root.dataset.mounted = "1";
  try {
    const response = await fetch("/overview.json", { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`Server returned HTTP ${response.status}`);
    }
    const data = await response.json();
    if (data?.project && typeof document !== "undefined") {
      document.title = `Meet Your Code — ${data.project}`;
    }
    const { teach, at: teachAt } = await loadTeach();
    const changes = await loadChanges(search);
    // Teaching asked for on the page (#9352); "From where I left off" only where a record of what was taught is kept.
    // Notes name the commit the chart and its lessons came from, read with them, never a later server's (null when
    // a restart fell between the two reads: then every note is refused and the page says reload).
    const at = drawnAt(response) === teachAt ? teachAt : null;
    const progress = await loadProgress();
    const asked =
      progress === undefined
        ? {}
        : progress.error || progress.at !== at
          ? { progress: loadProgress, error: progress.error || STALE_PAGE }
          : { progress: loadProgress, note: (id) => postNote(id, at), parts: progress.parts, at };
    const redraw = createApp(root, data, teach, postTeacher, modeStore, changes, postLessonLog, loadLearning, asked);
    const ok = !teach?.error && !changes?.error;
    // A lesson drawn whole that shows new parts is noted as taught once seen, so the next one marks them (#9349).
    if (ok && changes && newParts(changes).length) noteTaught(root, changes, redraw);
    return { root, ok };
  } catch (err) {
    root.innerHTML = `<div class="ov-error">Could not load project overview: ${esc(err?.message || err)}</div>`;
    return { root, ok: false };
  }
}

export const POLL_MS = 3000;

/** "FROM..TO", and " KIND" for a scheduled session (#9351): a review on the range a lesson showed is news too. */
export function lessonKey({ from, to, review }) {
  return `${from}..${to}${review ? ` ${review}` : ""}`;
}
// The favicon while a new lesson waits unseen: a red dot.
export const DOT_ICON =
  "data:image/svg+xml," +
  encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6" fill="#d9534f"/></svg>');

/** `title` marked while n lessons wait unseen, and plain at 0: "(n new) " in front, or with `words` (the reminder's
 * question, #9356) "(n) <words> · " so the question shows in the tab strip. Either earlier mark is dropped first. */
export function markedTitle(title, n, words = "") {
  let plain = String(title).replace(/^\(\d+ new\) /, "");
  if (/^\(\d+\) /.test(plain) && plain.includes(" · ")) plain = plain.slice(plain.indexOf(" · ") + 3);
  if (n <= 0) return plain;
  return words ? `(${n}) ${words} · ${plain}` : `(${n} new) ${plain}`;
}

/** Ask `/latest.json` every `every` ms for the newest lesson range (#9347) and call `onNew(range)` when it differs
 * from the range on show (`shown`, "FROM..TO"; null on the plain overview, which takes the first answer as on show
 * and follows only newer lessons). The range counts as shown only once `onNew` resolves true, so a redraw that
 * failed is tried again at the next ask. `onAnswer(said)` gets every answer first: how insistent to be and any
 * reminder (#9356). A 404 (no lessons for this folder) stops asking. */
export function watchLatest(onNew, { shown = "", fetchFn = fetch, every = POLL_MS, later = setTimeout, onAnswer = () => {} } = {}) {
  async function tick() {
    try {
      const response = await fetchFn("/latest.json", { cache: "no-store" });
      if (response.status === 404) return;
      const said = response.ok ? await response.json() : null;
      if (said) onAnswer(said);
      const key = said?.from && said?.to ? lessonKey({ from: said.from, to: said.to, review: said.session }) : "";
      if (shown === null && said) shown = key;
      if (key && key !== shown && (await onNew(said))) shown = key;
    } catch {
      // The server restarts for each new lesson, so a failed ask is expected: ask again next time.
    }
    later(tick, every);
  }
  tick();
}

/** The reminder that stays at the top of a lesson tab until the lesson is opened or snoozed (#9356, insistence
 * reminder), worded as chosen; empty when none waits. `told` is the newest /latest.json answer. */
export function renderReminder(told) {
  if (!told?.reminder) return "";
  return `<div class="ov-reminder" role="status">
      <span class="ov-reminder-words">${esc(told.words)}</span>
      <button type="button" data-action="reminder-seen">Show me</button>
      <button type="button" class="ov-skip" data-action="reminder-later">Later</button>
    </div>`;
}

/** Keep a lesson tab on the newest lesson without taking focus (#9347): a new range is drawn in place, and while
 * the tab is not being looked at its title counts the new ones and its favicon gets a dot, both cleared on view.
 * At insistence reminder (#9356) the marks and a reminder at the top stay, looked at or not, until "Show me" or
 * "Later"; with the question wording the title asks it. `shown` is the range drawn ("" when the first draw failed,
 * so it is drawn again; null on the plain overview). Closing the tab tells the server, so the next lesson opens a
 * tab again. */
function followLessons(root, shown) {
  const icon = document.querySelector('link[rel="icon"]');
  const plainIcon = icon?.getAttribute("href");
  const banner = document.getElementById("reminder");
  let unseen = 0;
  let told = {}; // the newest /latest.json answer
  const mark = () => {
    const n = told.reminder ? Math.max(unseen, 1) : unseen;
    document.title = markedTitle(document.title, n, told.wording === "question" ? told.words : "");
    icon?.setAttribute("href", n ? DOT_ICON : plainIcon);
    if (banner) banner.innerHTML = renderReminder(told);
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    unseen = 0;
    mark();
  });
  // Draw the lesson on `range` in place of whatever this tab shows; resolves to whether it drew whole on the page.
  // Draws run one after another, so a poll's redraw and Show me never both replace the same root.
  let drawing = Promise.resolve();
  const show = (range) => {
    const run = drawing.then(async () => {
      const search = `?${lessonSearch({ from: range.from, to: range.to, review: range.session })}`;
      history.replaceState(history.state, "", search);
      const drawn = await boot(root, search);
      root = drawn.root;
      return drawn.ok && root.isConnected !== false;
    });
    drawing = run.catch(() => false);
    return run;
  };
  // "Show me" draws the reminder's own lesson first, from any view, and ends the reminder only once it is drawn.
  let answering = false; // a second click while the first is in flight is dropped
  banner?.addEventListener("click", async (event) => {
    const action = event.target?.closest?.("[data-action]")?.getAttribute("data-action");
    const waiting = told.reminder;
    if (answering || !waiting || (action !== "reminder-seen" && action !== "reminder-later")) return;
    answering = true;
    try {
      if (action === "reminder-seen" && !(await show(waiting))) return;
      const reply = await postJson("/reminder", { action: action === "reminder-seen" ? "seen" : "later", ...waiting });
      if (reply.error) return;
      if (told.reminder === waiting) told = { ...told, reminder: null };
      unseen = 0;
      mark();
      if (action === "reminder-seen") root.querySelector?.(".ov-changes")?.scrollIntoView?.({ block: "start" });
    } finally {
      answering = false;
    }
  });
  addEventListener("pagehide", () => navigator.sendBeacon?.("/latest.json"));
  watchLatest(
    async (range) => {
      const ok = await show(range);
      if (ok && document.hidden) unseen += 1;
      mark();
      return ok;
    },
    {
      shown,
      onAnswer: (said) => {
        told = said;
        mark();
      },
    },
  );
}

// #9356: how lessons reach you, set on the page as with `lessons on`. The server keeps the settings and their words.
export const SETTINGS_TITLE = "How lessons reach you";
// #9398: Off, as `lessons off` does it; a preset turns lessons back on.
const OFF_ABOUT = "No lesson opens and no review comes, as with `meet-your-code lessons off`.";

/** The settings panel: three presets, then fine-tuning for how insistent and what the reminder says. `s` is
 * /settings.json; `asked` holds a change in flight (`pending`), the server's refusal (`error`), and whether
 * Fine-tune is open (`fine`). */
export function renderSettings(s, asked = {}) {
  if (!s) return "";
  if (!s.choices) {
    return `<section class="ov-settings"><h2>${esc(SETTINGS_TITLE)}</h2><div class="ov-error">Could not read the lesson settings: ${esc(s.error || "no answer")}</div></section>`;
  }
  const choice = (action, value, label, on, about = "") =>
    `<button type="button" class="ov-setting" data-action="${action}" data-value="${esc(value)}" aria-pressed="${on}"${asked.pending ? " disabled" : ""}>
        <span class="ov-setting-name">${esc(label)}</span>${about ? `<span class="ov-setting-about">${esc(about)}</span>` : ""}
      </button>`;
  const presets = Object.entries(s.choices.presets)
    .map(([key, p]) => choice("set-preset", key, p.name, Boolean(s.on && s.preset === key), p.about))
    .join("");
  const row = (action, field, options) =>
    Object.entries(options).map(([key, label]) => choice(action, key, label, Boolean(s.on && s[field] === key))).join("");
  const presetsHtml = `${presets}${choice("set-off", "off", "Off", !s.on, OFF_ABOUT)}`;
  const study = s.preset === "study-session" ? ` No tab opens when you merge; your one review a day comes at ${s.daily}.` : "";
  const now = !s.on
    ? "Lessons are off in this folder: no lesson opens and no review comes. To turn them back on, pick one of the others below."
    : s.problem
      ? `Lessons are set, but git will not run them: ${s.problem}`
      : s.preset
      ? `Now: ${s.choices.presets[s.preset].name}.${study}`
      : "Now: your own mix.";
  return `<section class="ov-settings" aria-label="${esc(SETTINGS_TITLE)}">
      <h2>${esc(SETTINGS_TITLE)}</h2>
      <p class="ov-settings-now">${esc(now)}</p>
      <div class="ov-settings-presets">${presetsHtml}</div>
      <details class="ov-settings-fine"${asked.fine ? " open" : ""}>
        <summary>Fine-tune</summary>
        <h3>How insistent</h3><div class="ov-settings-row">${row("set-insistence", "insistence", s.choices.insistence)}</div>
        <h3>The reminder says</h3><div class="ov-settings-row">${row("set-wording", "wording", s.choices.wordings)}</div>
      </details>
      ${s.schedule_problem ? `<div class="ov-error">${esc(s.schedule_problem)}</div>` : ""}
      ${asked.error ? `<div class="ov-error">${esc(asked.error)}</div>` : ""}
    </section>`;
}

const SETTING_OF = { "set-preset": "preset", "set-insistence": "insistence", "set-wording": "wording", "set-off": "off" };

/** Show the settings panel in `el` where this folder keeps lesson settings (/settings.json; none on a 404), and send
 * each choice to the server, which turns lessons on with it as `lessons on` would. */
export async function mountSettings(el, fetchFn = fetch, post = (body) => postJson("/settings", body)) {
  let s = await getJson("/settings.json", fetchFn, true);
  if (s === undefined) return;
  let asked = {};
  const draw = () => {
    asked = { ...asked, fine: Boolean(el.querySelector?.(".ov-settings-fine")?.open) };
    el.innerHTML = renderSettings(s, asked);
  };
  el.addEventListener("click", async (event) => {
    const target = event.target?.closest?.("[data-action]");
    const field = SETTING_OF[target?.getAttribute("data-action")];
    if (!field || asked.pending) return;
    asked = { ...asked, pending: true, error: null };
    draw();
    const reply = await post(field === "off" ? { off: true } : { [field]: target.getAttribute("data-value") });
    // A refusal that comes with the settings (Off, done but for a hook it left, #9398) shows them as they now are.
    if (reply.choices) s = reply;
    asked = { ...asked, pending: false, error: reply.error || null };
    draw();
  });
  draw();
}

if (typeof document !== "undefined" && typeof fetch === "function") {
  const root = document.getElementById("app");
  const query = new URLSearchParams(location.search);
  // A lesson tab (opened on a range) and the plain overview both follow new lessons, so quiet lessons (#9356) mark
  // whichever is open; the plain overview starts from the newest lesson so far, without redrawing it.
  const [from, to, review] = [query.get("from"), query.get("to"), query.get("review")];
  if (root) boot(root).then((drawn) => followLessons(drawn.root, !(from && to) ? null : drawn.ok ? lessonKey({ from, to, review }) : ""));
  const settings = document.getElementById("lesson-settings");
  if (settings) mountSettings(settings);
}
