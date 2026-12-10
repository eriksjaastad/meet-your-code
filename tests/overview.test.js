// The overview page's modules as functions, then once in a real browser against `meet-your-code DIR`.
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { chromium } from "playwright-core";
import {
  ANGLES,
  CHANGES_TITLE,
  MARKS_NOTE,
  NO_PATH_HINT,
  NO_PATH_LABEL,
  PACKAGES_TITLE,
  CARDS_SHOWN,
  QUESTIONS_TITLE,
  createApp,
  modeStore,
  postTeacher,
  renderCheck,
  renderFunctionCard,
  renderLesson,
  renderQuestionVisual,
  esc,
  initialState,
  lessonId,
  loadChanges,
  loadLearning,
  LEARNING_TITLE,
  NOTHING_NEW,
  STALE_PAGE,
  boot,
  TEACH_TITLE,
  NO_LESSONS,
  renderLearning,
  LOGGED_NOTE,
  mergeLesson,
  isRequest,
  noteTaught,
  postLessonLog,
  renderChanges,
  renderComponentLesson,
  renderPairLesson,
  renderHeader,
  renderOverview,
  renderPackages,
  safeUrl,
  DOT_ICON,
  markedTitle,
  watchLatest,
  lessonKey,
  REVIEW_TITLES,
  renderReminder,
  renderSettings,
  mountSettings,
  SETTINGS_TITLE,
} from "../src/meet_your_code/page/overview.js";

function samplePythonData() {
  return {
    project: "demo-py",
    skipped: ["tests", "build"],
    packages: [
      {
        name: "click",
        spec: ">=8.1",
        registry: "pypi",
        url: "https://pypi.org/project/click/",
        dev: false,
      },
      {
        name: "pytest",
        spec: ">=8.0",
        registry: "pypi",
        url: "https://pypi.org/project/pytest/",
        dev: true,
      },
    ],
    components: {
      groups: [
        { kind: "commands", components: ["demo"] },
        { kind: "scripts", components: ["worker"] },
      ],
      components: [
        {
          name: "demo",
          kind: "commands",
          ways_in: ["console script demo = cli:run"],
          roots: ["cli.py:run:3"],
          members: [
            { id: "cli.py:run:3", name: "run()", why: "entry point" },
          ],
        },
        {
          name: "worker",
          kind: "scripts",
          ways_in: ["python worker.py"],
          roots: ["worker.py:main:3"],
          members: [
            { id: "worker.py:main:3", name: "main()", why: "entry point" },
          ],
        },
      ],
      shared: [
        {
          name: "util.py",
          file: "sub/util.py",
          used_by: ["demo", "worker"],
          members: [
            {
              id: "sub/util.py:shared_helper:1",
              name: "shared_helper()",
              used_by: {
                demo: "reached from run()",
                worker: "reached from main()",
              },
            },
          ],
        },
      ],
      no_path_found: [
        { id: "sub/util.py:orphan_fn:5", name: "orphan_fn()" },
      ],
      arrows: [],
      entries_reaching_nothing: [],
      not_proven: [],
      files_not_read: [],
    },
    files: [
      { id: "cli.py", name: "cli.py", boxes: ["cli.py:run:3"], calls: [] },
      { id: "worker.py", name: "worker.py", boxes: ["worker.py:main:3"], calls: [] },
      {
        id: "sub/util.py",
        name: "util.py",
        boxes: ["sub/util.py:shared_helper:1", "sub/util.py:orphan_fn:5"],
        calls: [],
      },
    ],
    boxes: {
      "cli.py:run:3": {
        id: "cli.py:run:3",
        file: "cli.py",
        name: "run()",
        lines: [3, 8],
        plain: ["Reads the API token and delegates to shared_helper."],
        proven: "Calls shared_helper() and returns its result.",
        badges: ["env", "calls out"],
        security: [
          {
            fact: { kind: "env", how: "read", name: "API_TOKEN" },
            plain: "This reads API_TOKEN from the environment.",
            expert: "os.environ.get('API_TOKEN') reads API_TOKEN.",
          },
        ],
        text: "def run():\n    return shared_helper()\n",
        rest: null,
        calls: ["sub/util.py:shared_helper:1"],
      },
      "worker.py:main:3": {
        id: "worker.py:main:3",
        file: "worker.py",
        name: "main()",
        lines: [3, 6],
        plain: ["Runs the background job."],
        proven: null,
        badges: [],
        security: [],
        text: "def main():\n    return shared_helper()\n",
        rest: null,
        calls: ["sub/util.py:shared_helper:1"],
      },
      "sub/util.py:shared_helper:1": {
        id: "sub/util.py:shared_helper:1",
        file: "sub/util.py",
        name: "shared_helper()",
        lines: [1, 3],
        plain: ["Returns a constant value."],
        proven: null,
        badges: [],
        security: [],
        text: "def shared_helper():\n    return 1\n",
        rest: null,
        calls: [],
      },
      "sub/util.py:orphan_fn:5": {
        id: "sub/util.py:orphan_fn:5",
        file: "sub/util.py",
        name: "orphan_fn()",
        lines: [5, 7],
        plain: ["Standalone utility."],
        proven: null,
        badges: [],
        security: [],
        text: "def orphan_fn():\n    return 2\n",
        rest: null,
        calls: [],
      },
    },
  };
}

function sampleJsData() {
  return {
    project: "@acme/web-app",
    skipped: [],
    not_read: [],
    packages: [],
    components: null,
    js_components: {
      groups: [{ kind: "web pages", components: ["App"] }],
      components: [
        {
          name: "App",
          kind: "web pages",
          ways_in: ["createRoot render in src/app.tsx"],
          roots: ["src/app.tsx:greet:3"],
          members: [
            { id: "src/app.tsx:greet:3", name: "greet()", file: "src/app.tsx", why: "entry point" },
            { id: "src/util.ts:formatName:1", name: "formatName()", file: "src/util.ts", why: "reached from greet()" },
          ],
        },
      ],
      shared: [],
      no_path_found: [],
    },
    files: [
      { id: "src/app.tsx", boxes: ["src/app.tsx:greet:3"], imports: ["src/util.ts"] },
      { id: "src/util.ts", boxes: ["src/util.ts:formatName:1"], imports: [] },
    ],
    boxes: {
      "src/app.tsx:greet:3": {
        id: "src/app.tsx:greet:3", file: "src/app.tsx", name: "greet()", lines: [3, 5], plain: [], proven: null,
        badges: [], security: [], text: "export function greet(who) {}\n", rest: null, calls: ["src/util.ts:formatName:1"],
      },
      "src/util.ts:formatName:1": {
        id: "src/util.ts:formatName:1", file: "src/util.ts", name: "formatName()", lines: [1, 3], plain: [], proven: null,
        badges: [], security: [], text: "export function formatName(n) {}\n", rest: null, calls: [],
      },
    },
  };
}

// A root that records the click handler createApp installs, and a click on an element with these attributes.
function fakeRoot() {
  const listeners = new Map();
  const root = { innerHTML: "", addEventListener: (type, fn) => listeners.set(type, fn) };
  const click = (attrs) =>
    listeners.get("click")({ target: { closest: () => ({ getAttribute: (k) => attrs[k] ?? null }) } });
  const change = (name, value) =>
    listeners.get("change")?.({ target: { value, getAttribute: (k) => (k === "name" ? name : null) } });
  return { root, click, change };
}

function sampleTeach() {
  return {
    questions: [
      {
        id: "secrets",
        question: "Where do the secrets and configuration settings live?",
        concept: "Environment variables live on the computer, not in the code.",
        vibe_summary: "Your code touches the environment in 1 place, referencing API_KEY.",
        box_ids: ["cli.py:run:3", "gone.py:missing:1"],
      },
      { id: "libraries", question: "Which <libraries>?", concept: "c", vibe_summary: "v", box_ids: [] },
    ],
  };
}

test("a question opens its answer and lights its boxes, which stay lit while walking the components", () => {
  const data = samplePythonData();
  const { root, click } = fakeRoot();
  createApp(root, data, sampleTeach());
  assert.ok(root.innerHTML.includes(esc(QUESTIONS_TITLE)));
  assert.ok(root.innerHTML.includes("Which &lt;libraries&gt;?"));
  assert.equal(root.innerHTML.includes("<libraries>"), false);

  click({ "data-action": "select-question", "data-question": "secrets" });
  let html = root.innerHTML;
  assert.ok(html.includes("referencing API_KEY"));
  assert.ok(html.includes("Environment variables live on the computer"));
  assert.ok(html.includes('class="ov-fn-card ov-lit" data-box-id="cli.py:run:3"'));
  assert.equal(html.includes("gone.py"), false, "a box the overview does not have is never drawn");
  assert.ok(html.includes('data-question="secrets" aria-pressed="true"'));

  click({ "data-action": "back" });
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  click({ "data-action": "open-component", "data-component": "demo" });
  click({ "data-action": "open-file", "data-file": "cli.py" });
  assert.ok(root.innerHTML.includes('class="ov-fn-card ov-lit" data-box-id="cli.py:run:3"'));

  click({ "data-action": "select-question", "data-question": "libraries" });
  html = root.innerHTML;
  assert.ok(html.includes("No function or class Meet Your Code read is part of this answer."));
  assert.equal(html.includes("ov-lit"), false);
});

// A root whose form fields read from `fields`, so a click can send what the user typed.
function formRoot(fields) {
  const made = fakeRoot();
  made.root.querySelector = (sel) => {
    const name = sel.match(/name="([^"]+)"/)?.[1];
    return name in fields ? { value: fields[name] } : null;
  };
  return made;
}

test("explain cycles five angles with one button and teach-back sends the user's words", async () => {
  const data = samplePythonData();
  const fields = { teach_back: "  run() reads API_KEY  " };
  const { root, click } = formRoot(fields);
  const sent = [];
  let press = 0;
  createApp(root, data, sampleTeach(), async (body) => {
    sent.push(body);
    if (body.action === "teach_back") {
      return { source: "curriculum", verdict: "not_checked", what_the_code_does: "It reads API_KEY.",
               right: [], named: [{ text: "run() reads API_KEY from the environment", where: "lines 3-5 of run.py" }],
               wrong: [], missed: [] };
    }
    press += 1;
    const fromModel = press >= 4;
    return { source: fromModel ? "model" : "curriculum", style: body.style, angle: `Angle <${press}>`,
             lesson: `Lesson ${press} (${body.style}) <b>`, analogy: fromModel ? `Fresh analogy ${press}` : "Static cabinet.", check_question: "Where?" };
  });
  click({ "data-action": "select-question", "data-question": "secrets" });
  assert.equal(root.innerHTML.includes('<select name="style">'), false, "dropdown is replaced by one button");
  assert.ok(root.innerHTML.includes(">Explain it a different way</button>"));

  const shownLessons = [];
  for (let i = 0; i < 5; i += 1) {
    click({ "data-action": "explain", "data-question": "secrets" });
    if (i === 0) assert.ok(root.innerHTML.includes("Working on it"));
    await new Promise((r) => setTimeout(r, 0));
    // Self-check #5: the page must read and show the Python `angle` field on every press.
    assert.ok(root.innerHTML.includes(`Angle &lt;${i + 1}&gt;`), `missing angle on press ${i + 1}`);
    assert.ok(root.innerHTML.includes(`Lesson ${i + 1} (${ANGLES[i]}) &lt;b&gt;`));
    if (i === 1 || i === 2) assert.equal(root.innerHTML.includes("Static cabinet."), false, "offline angles do not repeat static analogy");
    if (i >= 3) assert.ok(root.innerHTML.includes(`Fresh analogy ${i + 1}`), "model replies show their fresh analogy");
    shownLessons.push(root.innerHTML.match(/Lesson \d+ \([^)]+\)/)[0]);
  }
  assert.equal(new Set(shownLessons).size, 5, "five presses show five different explanations");
  assert.deepEqual(sent.map((b) => b.style), ["analogy", "visual", "pseudocode", "story", "example"]);
  assert.equal(sent[0].avoid, undefined);
  assert.deepEqual(sent[1].avoid, ["Lesson 1 (analogy) <b>"]);
  assert.ok(sent[4].avoid.includes("Fresh analogy 4"));

  click({ "data-action": "teach-back", "data-question": "secrets" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "secrets", action: "teach_back", student_text: "run() reads API_KEY" });
  assert.ok(root.innerHTML.includes("can't tell whether your explanation is right"));
  assert.ok(root.innerHTML.includes("run() reads API_KEY"), "the typed words stay in the box");

  fields.teach_back = "   ";
  click({ "data-action": "teach-back", "data-question": "secrets" });
  assert.equal(sent.length, 6, "nothing is sent for an empty explanation");
  assert.ok(root.innerHTML.includes("write your explanation first"));
});

test("offline teach-back never shows a verdict; a model's verdict names who judged it", () => {
  const at = (text, where) => ({ text, where });
  // Even a result that (wrongly) carries `right` or `wrong` items offline never shows them as judged.
  const offline = renderCheck({ verdict: "not_checked", what_the_code_does: "demo is a command.", right: [at("R", "line 1 of r.py")],
                                named: [{ ...at("F", "line 2 of f.py"), point: "F, in f.py." }], wrong: [at("W", "line 3 of w.py")],
                                missed: [{ ...at("G", "line 4 of g.py"), point: "G, in g.py." }], not_found: [at("You wrote X_KEY, but …", "")] });
  assert.match(offline, /can't tell whether your explanation is right/);
  assert.equal(offline.split("can't tell").length - 1, 1, "said once");
  assert.doesNotMatch(offline, /got these right|got these wrong|judged|correct|Spot on|>R<|>W</i);
  // #9492: it opens with what the part does, then plain points naming the place in words, never bare line numbers.
  assert.ok(offline.indexOf("demo is a command.") < offline.indexOf("You named these"));
  assert.ok(offline.includes("<li>F, in f.py.</li>") && offline.includes("Your answer didn&#39;t mention:") && offline.includes("<li>G, in g.py.</li>"));
  assert.ok(offline.includes("Not found in your code:") && offline.includes("You wrote X_KEY"));
  assert.doesNotMatch(offline, /lines? \d+ of/);
  // At most three points the answer left out; no count of the rest.
  const long = renderCheck({ verdict: "not_checked", what_the_code_does: "x",
                             missed: Array.from({ length: 11 }, (_, n) => ({ ...at(`fact ${n}`, `line ${n + 1} of a.py`), point: `fact ${n}.` })) });
  assert.ok(long.includes("fact 2.") && !long.includes("fact 3.") && !long.includes("more"));
  // An unknown verdict is treated as unchecked, never as a pass.
  assert.match(renderCheck({ verdict: "perfect", what_the_code_does: "x" }), /can't tell/);
  const model = renderCheck({ source: "model", verdict: "needs_review", right: [at("reads A", "line 1 of a.py")],
                              wrong: [at("reads <K>", "lines 6-7 of <k>.py")], missed: [at("reads M", "")],
                              coach_reply: "Close.", what_the_code_does: "x" });
  assert.ok(model.includes("Your AI model judged something wrong or missing."));
  assert.ok(model.includes("its wording was not checked."));
  assert.ok(model.includes("You got these right:") && model.includes("You got these wrong:") && model.includes("You missed these:"));
  assert.ok(model.includes("reads &lt;K&gt; <span class=\"ov-where\">lines 6-7 of &lt;k&gt;.py</span>"));
  assert.ok(model.includes("<li>reads M</li>"), "an item with no parsed place shows no empty location");
  assert.match(renderCheck({ error: "<boom>" }), /Could not check this: &lt;boom&gt;/);
});

test("overlapping teacher requests never leave an answer stuck, and a double click sends once", async () => {
  const data = samplePythonData();
  const { root, click } = formRoot({ style: "analogy", teach_back: "it reads API_KEY" });
  const waiting = [];
  createApp(root, data, sampleTeach(), (body) => new Promise((resolve) => waiting.push({ body, resolve })));
  click({ "data-action": "select-question", "data-question": "secrets" });
  click({ "data-action": "explain", "data-question": "secrets" });
  click({ "data-action": "explain", "data-question": "secrets" });
  click({ "data-action": "teach-back", "data-question": "secrets" });
  assert.deepEqual(waiting.map((w) => w.body.action), ["explain", "teach_back"], "the second Explain is not sent");
  // Replies in the opposite order to the requests.
  waiting[1].resolve({ source: "curriculum", verdict: "not_checked", what_the_code_does: "It reads API_KEY." });
  await new Promise((r) => setTimeout(r, 0));
  waiting[0].resolve({ source: "curriculum", lesson: "The lesson." });
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(root.innerHTML.includes("The lesson."));
  assert.ok(root.innerHTML.includes("can't tell whether your explanation is right"));
  assert.equal(root.innerHTML.includes("Working on it"), false);
  assert.equal(root.innerHTML.includes("Checking…"), false);
});

test("what the user typed and explained survives leaving the question and coming back", async () => {
  const data = samplePythonData();
  const fields = { teach_back: "my <own> words" };
  const { root, click } = formRoot(fields);
  const sent = [];
  createApp(
    root,
    data,
    sampleTeach(),
    async (body) => (sent.push(body.style), { source: "curriculum", angle: "Everyday comparison", lesson: `Got ${body.style}` }),
    { get: () => "vibe", set() {} }
  );
  click({ "data-action": "select-question", "data-question": "secrets" });
  click({ "data-action": "explain", "data-question": "secrets" });
  await new Promise((r) => setTimeout(r, 0));
  click({ "data-action": "select-question", "data-question": "libraries" }); // leaving saves secrets' form & turn
  fields.teach_back = "";
  click({ "data-action": "select-question", "data-question": "secrets" });
  assert.ok(root.innerHTML.includes("Got analogy"));
  assert.ok(root.innerHTML.includes("my &lt;own&gt; words</textarea>"));
  click({ "data-action": "explain", "data-question": "secrets" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent, ["analogy", "visual"]);
});

// #9295: the lessons teach.py writes for the sample's components and shared file.
function lessonTeach() {
  const lesson = (id, name, walk) => ({
    id, kind: id.split(":")[0], name, question: `What is ${name} for?`, concept: "c",
    vibe_summary: `${name} is a command. It does <things>.`, pro_summary: `pro ${name}`, check_question: "q?",
    walk: walk.map((text) => ({ text })), box_ids: [],
  });
  return {
    questions: sampleTeach().questions,
    lessons: [
      lesson("component:python:demo", "demo", ["It starts at run(), an entry function of demo.", "run() calls <shared_helper>()."]),
      lesson("shared:python:sub/util.py", "sub/util.py", []),
      lesson("component:javascript:App", "App", ["It starts at greet()."]),
    ],
  };
}

test("clicking a component opens its own lesson: what it is for, the walk, the button and the practice box", async () => {
  const data = samplePythonData();
  const fields = { teach_back: "run calls the <helper>" };
  const { root, click } = formRoot(fields);
  const sent = [];
  createApp(root, data, lessonTeach(), async (body) => (sent.push(body), { source: "curriculum", lesson: `Told ${body.style}` }),
            { get: () => "vibe", set() {} });
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  click({ "data-action": "open-component", "data-component": "demo" });
  let html = root.innerHTML;
  assert.ok(html.includes("“What is demo for?”"));
  assert.ok(html.includes("It does &lt;things&gt;."), "the answer is escaped");
  assert.ok(html.includes("<li>run() calls &lt;shared_helper&gt;().</li>"), "the walk, one step per item, escaped");
  assert.ok(html.includes('data-action="explain" data-question="component:python:demo">Explain it a different way</button>'));
  assert.ok(html.includes('data-action="teach-back" data-question="component:python:demo"'));
  assert.ok(html.includes('data-action="open-file" data-file="cli.py"'), "the files are still there to open");

  click({ "data-action": "explain", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "component:python:demo", action: "explain", style: "analogy" });
  assert.ok(root.innerHTML.includes("Told analogy"));

  // Opening a file leaves the lesson; coming back finds the typed words and the lesson as they were.
  click({ "data-action": "open-file", "data-file": "cli.py" });
  assert.equal(root.innerHTML.includes("What is demo for?"), false, "a file view shows its functions, not the lesson");
  fields.teach_back = "";
  click({ "data-action": "back" });
  html = root.innerHTML;
  assert.ok(html.includes("run calls the &lt;helper&gt;</textarea>"));
  assert.ok(html.includes("Told analogy"));

  // A shared helper file has its own lesson, and says so when no walk reaches it.
  click({ "data-action": "back" });
  click({ "data-action": "select-tab", "data-tab": "shared" });
  click({ "data-action": "open-shared", "data-shared": "sub/util.py" });
  html = root.innerHTML;
  assert.ok(html.includes("“What is sub/util.py for?”"));
  assert.ok(html.includes("no step-by-step walk into this part"));
  assert.ok(html.includes('data-question="shared:python:sub/util.py"'));

  // With no lessons in the packet (an older server), a component opens as before.
  const bare = renderOverview(data, { ...initialState(data), tab: "group:commands", component: "demo" }, sampleTeach());
  assert.equal(bare.includes("ov-component-lesson"), false);
});

// #9352: three ways to ask for teaching on the local page.
test("Teach me walks the whole app in order, starts where you left off, and opens one part; each lesson seen is noted once", async () => {
  const data = samplePythonData();
  const { root, click } = fakeRoot();
  const tick = () => new Promise((r) => setTimeout(r, 0));
  const DEMO = "component:python:demo";
  const UTIL = "shared:python:sub/util.py";
  const notes = [];
  let parts = { [DEMO]: { at: "a".repeat(40) }, [UTIL]: null };
  const asked = { parts, progress: async () => ({ parts }), note: async (id) => (notes.push(id), { taught: [id] }) };
  createApp(root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, undefined, undefined, undefined, asked);
  let html = root.innerHTML;
  assert.ok(html.includes(`>${TEACH_TITLE}</h2>`));
  assert.ok(html.indexOf('data-action="teach-left-off"') < html.indexOf('data-action="teach-all"'), "where you left off comes first");
  assert.ok(html.includes("Starts at sub/util.py, the first part that is new or changed since you saw it."));
  assert.ok(html.includes("Every part, one at a time, in order: 2 parts."), "the JavaScript lesson has no part on this page");
  assert.deepEqual(notes, [], "the first screen notes nothing");

  // The whole app: every part in the packet's order, Next, then Done back on the first screen.
  click({ "data-action": "teach-all" });
  html = root.innerHTML;
  assert.ok(html.includes("The whole app: part 1 of 2, demo"));
  assert.ok(html.includes("“What is demo for?”"));
  await tick();
  assert.deepEqual(notes, [DEMO]);
  click({ "data-action": "tour-next" });
  html = root.innerHTML;
  assert.ok(html.includes("The whole app: part 2 of 2, sub/util.py"));
  assert.ok(html.includes("“What is sub/util.py for?”"));
  assert.ok(html.includes('data-action="tour-next">Done</button>'));
  await tick();
  assert.deepEqual(notes, [DEMO, UTIL]);
  click({ "data-action": "tour-next" });
  html = root.innerHTML;
  assert.equal(html.includes("ov-tour"), false);
  assert.ok(html.includes("That was every part of the app."));

  // From where I left off reads the record afresh: demo taught, so it walks sub/util.py alone.
  parts = { [DEMO]: { at: "a".repeat(40) }, [UTIL]: null };
  click({ "data-action": "teach-left-off" });
  await tick();
  html = root.innerHTML;
  assert.ok(html.includes("From where you left off: part 1 of 1, sub/util.py"));
  assert.ok(html.includes("“What is sub/util.py for?”"));
  assert.deepEqual(notes, [DEMO, UTIL], "a lesson already noted from this page is not sent again");
  click({ "data-action": "tour-next" });
  assert.ok(root.innerHTML.includes("That was everything new."));
  parts = { [DEMO]: { at: "a".repeat(40) }, [UTIL]: { at: "b".repeat(40) } };
  click({ "data-action": "teach-left-off" });
  await tick();
  assert.ok(root.innerHTML.includes(NOTHING_NEW));
  assert.equal(root.innerHTML.includes("ov-tour"), false);

  // One part: a plain list of the parts, and a pick opens its lesson with no walk.
  click({ "data-action": "teach-pick" });
  html = root.innerHTML;
  assert.ok(html.includes('data-action="teach-pick" aria-expanded="true"'));
  assert.ok(html.includes(`data-action="teach-open" data-part="${DEMO}"`));
  assert.ok(html.includes(`data-part="${esc(UTIL)}"`));
  click({ "data-action": "teach-open", "data-part": DEMO });
  html = root.innerHTML;
  assert.ok(html.includes("“What is demo for?”"));
  assert.equal(html.includes("ov-tour"), false);
});

test("Teach me drops a late answer after another click and notes only a lesson drawn in a tab being looked at", async () => {
  const data = samplePythonData();
  const tick = () => new Promise((r) => setTimeout(r, 0));
  const DEMO = "component:python:demo";
  const UTIL = "shared:python:sub/util.py";
  const parts = { [DEMO]: null, [UTIL]: null };
  let answer;
  const notes = [];
  const asked = { parts, at: "c".repeat(40), progress: () => new Promise((r) => (answer = r)), note: async (id) => (notes.push(id), { taught: [id] }) };
  const start = (doc) => {
    const saved = globalThis.document;
    globalThis.document = doc;
    try {
      const made = fakeRoot();
      createApp(made.root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, undefined, undefined, async () => ({ weeks: [] }), asked);
      return made;
    } finally {
      globalThis.document = saved;
    }
  };

  // Left off, then the whole app before its answer: the answer comes late and is dropped.
  let { root, click } = start(undefined);
  click({ "data-action": "teach-left-off" });
  click({ "data-action": "teach-all" });
  answer({ at: asked.at, parts: { [DEMO]: { at: asked.at }, [UTIL]: null } });
  await tick();
  assert.ok(root.innerHTML.includes("The whole app: part 1 of 2, demo"));

  // Left off, then "Am I learning?": the lesson it would open is not drawn, so it is not noted.
  ({ root, click } = start(undefined));
  notes.length = 0;
  click({ "data-action": "teach-left-off" });
  click({ "data-action": "open-learning" });
  answer({ at: asked.at, parts });
  await tick();
  assert.deepEqual(notes, []);
  assert.equal(root.innerHTML.includes("ov-tour"), false);

  // A server now on newer code: the page says reload, and walks nothing.
  ({ root, click } = start(undefined));
  click({ "data-action": "teach-left-off" });
  answer({ at: "d".repeat(40), parts });
  await tick();
  assert.ok(root.innerHTML.includes("This page shows older code than the folder has now: reload it to go on."));
  assert.equal(root.innerHTML.includes("ov-tour"), false);

  // A hidden tab notes the lesson on show only once it is looked at, and a detached page notes nothing.
  const listeners = new Set();
  const doc = { hidden: true, addEventListener: (t, fn) => listeners.add(fn), removeEventListener: (t, fn) => listeners.delete(fn) };
  ({ root, click } = start(doc));
  notes.length = 0;
  click({ "data-action": "teach-open", "data-part": DEMO });
  await tick();
  assert.deepEqual(notes, []);
  doc.hidden = false;
  for (const fn of [...listeners]) fn();
  await tick();
  assert.deepEqual(notes, [DEMO]);
  root.isConnected = false;
  click({ "data-action": "teach-open", "data-part": UTIL });
  await tick();
  assert.deepEqual(notes, [DEMO]);
});

test("boot notes lessons with the commit its chart and lessons came from, and none when a restart fell between its reads", async (t) => {
  const A = "a".repeat(40);
  const B = "b".repeat(40);
  const teach = lessonTeach();
  const run = async (overviewAt, teachAt, taughtAt) => {
    const posts = [];
    const json = (body, at) => new Response(JSON.stringify(body), { headers: at ? { "X-Meet-Your-Code-At": at } : {} });
    t.mock.method(globalThis, "fetch", async (path, init) => {
      if (init?.method === "POST") return posts.push(JSON.parse(init.body)), json({ taught: [] });
      if (path === "/overview.json") return json(samplePythonData(), overviewAt);
      if (path === "/teach.json") return json(teach, teachAt);
      if (path === "/taught.json") return json({ at: taughtAt, parts: {} });
      return new Response("", { status: 404 });
    });
    const { root, click } = fakeRoot();
    root.dataset = {};
    await boot(root, "");
    const home = root.innerHTML; // the first screen, where "From where I left off" says why it cannot go on
    click({ "data-action": "teach-open", "data-part": "component:python:demo" });
    await new Promise((r) => setTimeout(r, 0));
    t.mock.restoreAll();
    return { html: home, posts };
  };
  const agreed = await run(A, A, A);
  assert.deepEqual(agreed.posts, [{ part: "component:python:demo", at: A }]);
  assert.equal(agreed.html.includes(STALE_PAGE), false);
  for (const [o, te, ta] of [[A, B, B], [A, A, B]]) {
    const stale = await run(o, te, ta);
    assert.deepEqual(stale.posts, [], `${o[0]} ${te[0]} ${ta[0]}: nothing noted`);
    assert.ok(stale.html.includes(STALE_PAGE));
  }
});

test("Teach me says where you left off could not be read, says a failed note once, and is absent on /try/", async () => {
  const data = samplePythonData();
  const tick = () => new Promise((r) => setTimeout(r, 0));
  const { root, click } = fakeRoot();
  let notes = 0;
  const asked = { progress: async () => ({ error: "git <broke>" }), note: async () => (notes++, { error: "disk <full>" }) };
  createApp(root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, undefined, undefined, undefined, asked);
  click({ "data-action": "teach-left-off" });
  await tick();
  assert.ok(root.innerHTML.includes("Could not tell where you left off: git &lt;broke&gt;"));
  click({ "data-action": "teach-open", "data-part": "component:python:demo" });
  await tick();
  assert.ok(root.innerHTML.includes("Could not note that you saw this lesson, so it may be taught again: disk &lt;full&gt;"));
  assert.equal(notes, 1, "the redraw after a failure does not send it again");

  // Outside git: the whole app and one part, but no "From where I left off" and no notes.
  const plain = fakeRoot();
  createApp(plain.root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, undefined, undefined, undefined, {});
  assert.ok(plain.root.innerHTML.includes('data-action="teach-all"'));
  assert.equal(plain.root.innerHTML.includes("teach-left-off"), false);
  plain.click({ "data-action": "teach-open", "data-part": "component:python:demo" });
  assert.ok(plain.root.innerHTML.includes("“What is demo for?”"));

  // /try/ passes nothing: no Teach me at all.
  assert.equal(renderOverview(data, initialState(data), lessonTeach()).includes(TEACH_TITLE), false);
});

// #9326: what /changes.json says a merge changed in the sample project.
function sampleChanges() {
  return {
    drawn: "match",
    commits: ["Merge pull request #9", "feat: Make <demo> faster (#1)"],
    commit_count: 2,
    parts: [
      { kind: "component", language: "python", name: "demo", files: ["cli.py"] },
      { kind: "shared", language: "python", name: "sub/util.py", files: ["sub/util.py"] },
    ],
    outside: ["README.md"],
    deleted: ["old <thing>.py"],
  };
}

test("a merge's page opens on what it changed; the changed parts are marked and lead to their lessons", async () => {
  const data = samplePythonData();
  const { root, click } = formRoot({});
  const sent = [];
  createApp(root, data, lessonTeach(), async (body) => (sent.push(body), { source: "curriculum", lesson: "Told" }),
            { get: () => "vibe", set() {} }, sampleChanges());
  let html = root.innerHTML;
  assert.ok(html.includes(CHANGES_TITLE));
  assert.ok(html.indexOf(CHANGES_TITLE) < html.indexOf("Explore the parts of your app"), "the merge comes first");
  assert.ok(html.indexOf(CHANGES_TITLE) < html.indexOf("ov-questions"), "before the questions too, which lead on a phone");
  assert.match(html, /data-name="sub\/util.py">\s*<div class="ov-card-head"><span class="ov-card-title mono">util.py<\/span>/, "short name, no language");
  assert.ok(html.includes("<li>feat: Make &lt;demo&gt; faster (#1)</li>"), "commit subjects, escaped");
  assert.ok(html.includes(`<p class="ov-card-meta">${MARKS_NOTE}</p>`), "the marks' known limit, said once under the heading");
  assert.ok(html.includes('data-action="open-changed" data-section="py" data-kind="component" data-name="demo"'));
  assert.ok(html.includes('data-action="open-changed" data-section="py" data-kind="shared" data-name="sub/util.py"'));
  assert.ok(html.includes('<li class="mono">README.md</li>'), "a changed file in no part, by name");
  assert.ok(html.includes('<li class="mono">old &lt;thing&gt;.py</li>'), "a deleted file, escaped");
  // The group cards say how many of their parts changed; a group with none says nothing.
  assert.match(html, /ov-card ov-changed" data-action="select-tab" data-tab="group:commands">[\s\S]*?1 changed/);
  assert.match(html, /class="ov-card" data-action="select-tab" data-tab="group:scripts"/);
  assert.match(html, /ov-card ov-changed" data-action="select-tab" data-tab="shared"/);

  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  assert.ok(root.innerHTML.includes('class="ov-card ov-changed" data-action="open-component" data-component="demo"'));
  click({ "data-action": "select-tab", "data-tab": "group:scripts" });
  assert.ok(root.innerHTML.includes('class="ov-card" data-action="open-component" data-component="worker"'), "unchanged is unmarked");
  assert.equal(root.innerHTML.includes("ov-changed-badge"), false);
  click({ "data-action": "back" });

  // From the list, a changed part opens its own lesson, with the explain button and Practice your answer.
  click({ "data-action": "open-changed", "data-section": "py", "data-kind": "component", "data-name": "demo" });
  html = root.innerHTML;
  assert.ok(html.includes("“What is demo for?”"));
  assert.ok(html.includes('data-action="explain" data-question="component:python:demo"'));
  assert.ok(html.includes('data-action="teach-back" data-question="component:python:demo"'));
  assert.equal(html.includes(CHANGES_TITLE), false, "the lesson stands alone");
  click({ "data-action": "explain", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(sent.at(-1).question_id, "component:python:demo");
  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes(CHANGES_TITLE), "Back returns to the merge");
  click({ "data-action": "open-changed", "data-section": "py", "data-kind": "shared", "data-name": "sub/util.py" });
  assert.ok(root.innerHTML.includes("“What is sub/util.py for?”"));
});

test("without a merge the page is as before, and a merge the server could not read says why", () => {
  const data = samplePythonData();
  const plain = renderOverview(data, initialState(data), lessonTeach());
  assert.equal(plain, renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, undefined));
  assert.equal(plain.includes(CHANGES_TITLE), false);
  assert.equal(plain.includes("ov-changed"), false);
  assert.equal(renderChanges(undefined), "");
  const failed = renderChanges({ error: "git diff failed: <bad>" });
  assert.ok(failed.includes("Could not read what this merge changed: git diff failed: &lt;bad&gt;"));
  const empty = renderChanges({ drawn: "match", commits: [], parts: [], outside: [], deleted: [] });
  assert.ok(empty.includes("It changed no charted part of your program."));
  assert.equal(empty.includes(MARKS_NOTE), false, "no marks, no note about them");
  for (const [drawn, why] of [["other_commit", "a different commit"], ["uncommitted", "uncommitted changes"]]) {
    const unplaced = renderChanges({ drawn, commits: ["c"], parts: [], outside: ["a.py"], deleted: [] });
    assert.ok(unplaced.includes(why), drawn);
    assert.equal(unplaced.includes("It changed no charted part"), false, "never claims no part changed when it could not tell");
    assert.ok(unplaced.includes('<h3 class="ov-changes-sub">Changed files</h3>'));
    assert.equal(unplaced.includes(MARKS_NOTE), false);
  }
  const long = renderChanges({ ...sampleChanges(), commits: ["one"], commit_count: 51 });
  assert.ok(long.includes("<li>+50 more</li>"));
});

test("a teach-worthy change in no part shows its functions at file:line and the parser's reasons (#9399)", () => {
  // The taxonomy step-4 shape: a signIn callback added to the NextAuth options in lib/auth.ts, which no part owns.
  const uncharted = [{
    file: "lib/auth.ts",
    functions: [{ name: "signIn", line: 73, how: "new" }],
    reasons: ["new function: signIn in lib/auth.ts", "lib/auth.ts now reads a secret or setting from the environment: process.env.ALLOWED_EMAIL_DOMAIN"],
    plain: ["It adds a new function signIn.", "It now reads the setting ALLOWED_EMAIL_DOMAIN."],
  }];
  const html = renderChanges({ drawn: "match", commits: ["feat: restrict sign-in"], parts: [], outside: ["lib/auth.ts", "README.md"], deleted: [], uncharted });
  assert.ok(html.includes("It changed no charted part of your program, only the files below."));
  assert.ok(html.includes("What it changed outside the charted parts"));
  assert.ok(html.includes('New function <span class="mono">signIn</span> at <span class="mono">lib/auth.ts:73</span>'));
  // Plain words first (#9400); the parser's exact words fold under them, closed.
  assert.ok(html.includes('<p class="ov-card-meta">What changed:</p><ul class="ov-changes-files"><li>It adds a new function signIn.</li>'));
  assert.ok(html.includes('<details class="ov-notice-list"><summary>Exact details</summary>'));
  assert.ok(html.includes('<li class="mono">lib/auth.ts now reads a secret or setting from the environment: process.env.ALLOWED_EMAIL_DOMAIN</li>'));
  assert.ok(html.indexOf("What changed:") < html.indexOf("Exact details"));
  assert.equal(html.includes("What the parser found"), false);
  assert.ok(html.includes('<h3 class="ov-changes-sub">Other changed files in no part</h3>'));
  assert.ok(html.includes('<li class="mono">README.md</li>'));
  assert.equal(html.includes('<li class="mono">lib/auth.ts</li>'), false, "a file shown with its functions is not listed again");
  // Drawn from another commit: the same detail, never a claim about parts.
  const other = renderChanges({ drawn: "other_commit", commits: [], parts: [], outside: ["lib/auth.ts"], deleted: [], uncharted });
  assert.ok(other.includes("What it changed, file by file"));
  assert.equal(other.includes("It changed no charted part"), false);
  assert.equal(other.includes("Changed files</h3>"), false, "nothing left to list");
  // Escaped, and a function without a line names the file alone.
  const odd = renderChanges({ drawn: "match", commits: [], parts: [], outside: ["<a>.ts"], deleted: [],
    uncharted: [{ file: "<a>.ts", functions: [{ name: "<b>", line: null, how: "changed" }], reasons: [] }] });
  assert.ok(odd.includes('Changed function <span class="mono">&lt;b&gt;</span> at <span class="mono">&lt;a&gt;.ts</span>'));
  assert.equal(odd.includes("What the parser found"), false);
  const failed = renderChanges({ drawn: "match", commits: [], parts: [], outside: ["a.ts"], deleted: [], uncharted_error: "Could not read <x>" });
  assert.ok(failed.includes('<p class="ov-error" role="alert">Could not read &lt;x&gt;</p>'));
});

test("changed parts come first in their lists, and a JavaScript one opens under its own language", () => {
  const data = { ...samplePythonData(), js_components: sampleJsData().js_components };
  Object.assign(data.boxes, sampleJsData().boxes);
  // A second command and a second shared file, listed after the first ones; only the later ones changed.
  data.components.components.push({ name: "zeta", kind: "commands", ways_in: [], roots: [], members: [] });
  data.components.groups[0].components.push("zeta");
  data.components.shared.push({ name: "b.py", file: "sub/b.py", used_by: ["demo", "worker"], members: [] });
  const changes = {
    drawn: "match", commits: [], outside: [], deleted: [],
    parts: [
      { kind: "component", language: "python", name: "zeta", files: ["zeta.py"] },
      { kind: "shared", language: "python", name: "sub/b.py", files: ["sub/b.py"] },
      { kind: "component", language: "javascript", name: "App", files: ["src/App.jsx"] },
    ],
  };
  const { root, click } = fakeRoot();
  createApp(root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, changes);
  const top = root.innerHTML.slice(root.innerHTML.indexOf(CHANGES_TITLE), root.innerHTML.indexOf("ov-layout"));
  const listed = [...top.matchAll(/data-action="open-changed" data-section="([a-z]+)" data-kind="[a-z]+" data-name="([^"]+)"/g)].map((m) => `${m[1]}:${m[2]}`);
  assert.deepEqual(listed, ["py:zeta", "py:sub/b.py", "js:App"], "every changed part, each under its own language");
  assert.ok(top.includes("zeta (Python)") && top.includes("App (JavaScript / TypeScript)"), "both languages changed, so each is named");
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  let html = root.innerHTML;
  assert.ok(html.indexOf('data-component="zeta"') < html.indexOf('data-component="demo"'), "the changed command moves first");
  assert.ok(html.includes('class="ov-card ov-changed" data-action="open-component" data-component="zeta"'));
  assert.ok(html.includes('class="ov-card" data-action="open-component" data-component="demo"'));
  click({ "data-action": "select-tab", "data-tab": "shared" });
  html = root.innerHTML;
  assert.ok(html.indexOf('data-shared="sub/b.py"') < html.indexOf('data-shared="sub/util.py"'), "the changed shared file moves first");
  assert.ok(html.includes('class="ov-card" data-action="open-shared" data-shared="sub/util.py"'));
  click({ "data-action": "back" });
  click({ "data-action": "open-changed", "data-section": "js", "data-kind": "component", "data-name": "App" });
  html = root.innerHTML;
  assert.ok(html.includes("“What is App for?”"), "the JavaScript lesson, not a Python one");
  assert.ok(html.includes('data-question="component:javascript:App"'));
  click({ "data-action": "back" });
  click({ "data-action": "select-section", "data-section": "js" });
  assert.match(root.innerHTML, /ov-card ov-changed" data-action="select-tab" data-tab="group:web pages">[\s\S]*?1 changed/);
});

test("loadChanges asks only when the address carries both ends of the merge", async () => {
  const asked = [];
  const answer = (status, body) => async (url) => (asked.push(url), { ok: status === 200, status, json: async () => body });
  assert.equal(await loadChanges("", answer(200, {})), undefined);
  assert.equal(await loadChanges(`?from=${"a".repeat(40)}`, answer(200, {})), undefined);
  assert.deepEqual(asked, []);
  const got = await loadChanges(`?from=${"a".repeat(40)}&to=${"b".repeat(40)}`, answer(200, { parts: [] }));
  assert.deepEqual(got, { parts: [] });
  assert.equal(asked[0], `/changes.json?from=${"a".repeat(40)}&to=${"b".repeat(40)}`);
  assert.deepEqual(await loadChanges("?from=x&to=y", answer(400, { error: "not a full commit id: 'x'" })), { error: "not a full commit id: 'x'" });
  assert.deepEqual(await loadChanges("?from=x&to=y", answer(404, null)), { error: "Server returned HTTP 404" });
  assert.deepEqual(await loadChanges("?from=x&to=y", async () => { throw new Error("offline"); }), { error: "offline" });
});

// #9327: the merge asks one question, the first changed part's own, and logs the answer or the skip once.
const FROM = "a".repeat(40);
const TO = "b".repeat(40);
const mergeChanges = (extra = {}) => ({ ...sampleChanges(), from: FROM, to: TO, asked: null, ...extra });
const question = (html) => html.slice(html.indexOf("ov-merge-question"), html.indexOf("ov-layout"));

test("a merge that changed a part asks that part's own question; one with no part asks nothing", () => {
  const data = samplePythonData();
  const html = renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, mergeChanges());
  assert.ok(html.includes("One question about this merge"));
  assert.ok(question(html).includes("“What is demo for?”"), "the first changed part's lesson question");
  assert.ok(html.includes('data-action="merge-answer" data-question="component:python:demo"'));
  assert.ok(html.includes('data-action="merge-skip" data-question="component:python:demo"'));
  assert.equal(mergeLesson(mergeChanges(), lessonTeach()).id, "component:python:demo");
  // A first part with no lesson is passed over for the next one that has one.
  const later = { ...mergeChanges(), parts: [{ kind: "component", language: "python", name: "nolesson", files: [] }, sampleChanges().parts[1]] };
  assert.equal(mergeLesson(later, lessonTeach()).id, "shared:python:sub/util.py");
  for (const none of [mergeChanges({ parts: [] }), mergeChanges({ drawn: "other_commit", parts: [] }), { error: "git failed" }]) {
    const page = renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, none);
    assert.equal(page.includes("ov-merge-question"), false, JSON.stringify(none));
  }
  // An already-answered or skipped merge says so instead of asking again.
  for (const [outcome, word] of [["answered", "Answered"], ["skipped", "Skipped"]]) {
    const asked = { outcome, question: "What is <demo> for?" };
    const page = question(renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, mergeChanges({ asked })));
    assert.ok(page.includes(`<strong>${word}</strong>`), outcome);
    assert.ok(page.includes("“What is &lt;demo&gt; for?”"), "the logged question, escaped");
    assert.ok(page.includes(esc(LOGGED_NOTE)));
    assert.equal(page.includes("merge_answer"), false, "no second chance to answer");
  }
  const broken = question(renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, mergeChanges({ asked: { error: "could not read the learning log: <x>" } })));
  assert.ok(broken.includes("could not read the learning log: &lt;x&gt;"));
  assert.equal(broken.includes("merge_answer"), false);
});

// #9349: a part the server says was taught before and is unchanged since is marked taught, never taught as new.
test("a part already taught is marked taught, not counted or asked about as new", () => {
  const data = samplePythonData();
  const [demo, util] = sampleChanges().parts;
  const changes = mergeChanges({ parts: [{ ...demo, taught: { at: FROM, date: "2026-12-05T10:00:00+01:00" } }, { ...util, taught: null }] });
  const html = renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, changes);
  const taughtAt = html.indexOf("Already taught, unchanged since");
  assert.ok(taughtAt > html.indexOf("Parts of your program it changed"));
  assert.match(html.slice(taughtAt), /class="ov-card ov-taught" data-action="open-changed" data-section="py" data-kind="component" data-name="demo">[\s\S]*?<span class="ov-taught-badge">taught<\/span>/);
  assert.match(html.slice(0, taughtAt), /class="ov-card ov-changed" data-action="open-changed"[^>]*data-name="sub\/util.py"/);
  assert.equal(mergeLesson(changes, lessonTeach()).id, "shared:python:sub/util.py", "the question is the new part's");
  assert.match(html, /class="ov-card" data-action="select-tab" data-tab="group:commands"/, "its group is not marked changed");
  // Only taught parts: no question and no "changed no part", the taught list alone.
  const all = mergeChanges({ parts: [{ ...demo, taught: { at: FROM } }] });
  const page = renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, all);
  assert.equal(page.includes("ov-merge-question"), false);
  assert.equal(page.includes("It changed no charted part"), false);
  assert.equal(page.includes("Parts of your program it changed"), false);
  assert.ok(page.includes(MARKS_NOTE));
  // A failed note is said, so the next lesson teaching it again is no surprise.
  const failed = renderChanges(mergeChanges({ recorded: { error: "disk <full>" } }), data);
  assert.ok(failed.includes("Could not note what this lesson taught, so the next one may teach it again: disk &lt;full&gt;"));
});

test("a lesson is noted as taught only once it is seen, and not when a newer one replaced it first", async () => {
  const doc = () => {
    const listeners = new Set();
    return {
      hidden: true,
      addEventListener: (_, f) => listeners.add(f),
      removeEventListener: (_, f) => listeners.delete(f),
      show(hidden = false) {
        this.hidden = hidden;
        for (const f of [...listeners]) f();
      },
    };
  };
  const tick = () => new Promise((ok) => setImmediate(ok));
  const sent = [];
  const post = async (body) => (sent.push(body), { taught: [] });
  // A hidden tab: nothing until it is looked at, then once.
  const hidden = doc();
  noteTaught({ isConnected: true }, mergeChanges(), () => {}, post, hidden);
  await tick();
  assert.deepEqual(sent, []);
  hidden.show(true); // still hidden
  hidden.show();
  hidden.show();
  await tick();
  assert.deepEqual(sent, [{ from: FROM, to: TO }]);
  // Replaced by a newer lesson before it was seen: never noted.
  const replaced = doc();
  noteTaught({ isConnected: false }, mergeChanges(), () => {}, post, replaced);
  replaced.show();
  await tick();
  assert.equal(sent.length, 1);
  // In view: noted at once; a refusal is kept and the page redrawn to say it.
  const changes = mergeChanges();
  let redrawn = 0;
  await noteTaught({ isConnected: true }, changes, () => redrawn++, async () => ({ error: "disk full" }), { hidden: false });
  assert.deepEqual([changes.recorded.error, redrawn], ["disk full", 1]);
});

test("skipping posts once, with the merge's range, and the page says Skipped", async () => {
  const data = samplePythonData();
  const { root, click } = formRoot({ merge_answer: "half typed" });
  const logged = [];
  let release;
  const postLog = (body) => (logged.push(body), new Promise((resolve) => (release = resolve)));
  createApp(root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, mergeChanges(), postLog);
  click({ "data-action": "merge-skip", "data-question": "component:python:demo" });
  click({ "data-action": "merge-skip", "data-question": "component:python:demo" });
  assert.ok(root.innerHTML.includes("Saving…"));
  release({ asked: { outcome: "skipped", question: "What is demo for?" }, check: null });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(logged, [{ from: FROM, to: TO, question_id: "component:python:demo", question: "What is demo for?", outcome: "skipped" }], "one post, no answer text");
  assert.ok(question(root.innerHTML).includes("<strong>Skipped</strong>"));
  click({ "data-action": "merge-answer", "data-question": "component:python:demo" });
  assert.equal(logged.length, 1, "a done question posts nothing more");
});

test("answering posts the words once and shows the coaching the server ran; a refusal is said", async () => {
  const data = samplePythonData();
  const fields = { merge_answer: "" };
  const { root, click } = formRoot(fields);
  const logged = [];
  const check = { source: "curriculum", verdict: "not_checked", what_the_code_does: "demo runs <things>", named: [], missed: [{ text: "run() calls helper()" }] };
  const replies = [{ error: "the learning log is full" }, { asked: { outcome: "answered", question: "What is demo for?" }, check }];
  const postLog = async (body) => (logged.push(body), replies.shift());
  createApp(root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, mergeChanges(), postLog);
  click({ "data-action": "merge-answer", "data-question": "component:python:demo" });
  assert.ok(root.innerHTML.includes("write your answer first, or skip it"));
  assert.equal(logged.length, 0, "an empty answer is not sent");
  fields.merge_answer = "  demo runs the helper  ";
  click({ "data-action": "merge-answer", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(root.innerHTML.includes("Not saved: the learning log is full"));
  assert.ok(root.innerHTML.includes("demo runs the helper  </textarea>"), "the words are kept to try again");
  click({ "data-action": "merge-answer", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(logged.length, 2);
  assert.deepEqual(logged[1], { from: FROM, to: TO, question_id: "component:python:demo", question: "What is demo for?", outcome: "answered", answer: "demo runs the helper" });
  const html = question(root.innerHTML);
  assert.ok(html.includes("<strong>Answered</strong>"));
  assert.ok(html.includes("demo runs &lt;things&gt;"), "the coaching result, as Practice your answer shows it");
  assert.ok(html.includes("run() calls helper()"));
  // A 409 (already answered in another tab) carries how it went, and the page shows that.
  const again = formRoot({ merge_answer: "x" });
  createApp(again.root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, mergeChanges(),
            async () => ({ error: "already", asked: { outcome: "skipped", question: "What is demo for?" } }));
  again.click({ "data-action": "merge-answer", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(question(again.root.innerHTML).includes("<strong>Skipped</strong>"));
});

// #9492: a request typed in the answer box is not an answer; a part charted before asks about what changed in it.
test("a request in the merge answer box opens the part's walk and logs nothing", async () => {
  const facts = ["OLD_DEFAULT_PLAN", "DEFAULT_PLAN.exists"];
  for (const text of ["teach me how the code works", "Explain it", "show me the code", "help me understand this", "How does it work?",
                      "is it the command?", "what is this", "I don't understand", "help", "why is this here"]) {
    assert.ok(isRequest(text, facts), text);
  }
  for (const text of ["demo runs the helper", "It explains the plan as a chart.", "main shows how the code works", "it starts the server?",
                      "it no longer checks the old plan name?", "How does it work", "what does main do",
                      "does it stop reading OLD_DEFAULT_PLAN?", "What does it do? It stops reading the old plan file for good now"]) {
    assert.equal(isRequest(text, facts), false, text);
  }
  const data = samplePythonData();
  const fields = { merge_answer: "teach me how the code works" };
  const { root, click } = formRoot(fields);
  const logged = [];
  createApp(root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, mergeChanges(), async (body) => (logged.push(body), {}));
  click({ "data-action": "merge-answer", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(logged, [], "nothing logged as an answer");
  assert.ok(root.innerHTML.includes("ov-component-lesson") && root.innerHTML.includes("It starts at run()"), "the walk is open");
  assert.equal(root.innerHTML.includes("ov-merge-question"), false);
  click({ "data-action": "back" });
  assert.ok(question(root.innerHTML).includes('data-action="merge-answer"'), "the question still waits");
  assert.ok(question(root.innerHTML).includes("teach me how the code works</textarea>"), "the words typed stay in the box");
  // A hedged answer phrased as a question is graded, not taken for a request.
  fields.merge_answer = "it starts the server?";
  click({ "data-action": "merge-answer", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(logged.map((b) => b.answer), ["it starts the server?"]);
  logged.length = 0;
  // A request about a part the page cannot open is still never logged.
  const lost = formRoot({ merge_answer: "explain this" });
  createApp(lost.root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} },
            mergeChanges({ parts: [{ kind: "component", language: "python", name: "demo", files: [] }] }), async (body) => (logged.push(body), {}));
  lost.click({ "data-action": "merge-answer", "data-question": "component:python:gone" });
  assert.deepEqual(logged, []);
  assert.ok(lost.root.innerHTML.includes("that reads as a question, not an answer"));
  // The server's question about what changed replaces the lesson's own.
  const asked = "This merge changed run in cli.py: it no longer uses OLD_PLAN. What does run do differently now?";
  const [demo, util] = sampleChanges().parts;
  const changes = mergeChanges({ parts: [{ ...demo, question: asked }, util] });
  assert.equal(mergeLesson(changes, lessonTeach()).question, asked);
  assert.equal(mergeLesson(changes, lessonTeach()).id, "component:python:demo");
  const page = renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, changes);
  assert.ok(question(page).includes(`“${asked}”`));
});

test("postLessonLog keeps the server's fields on a refusal", async () => {
  const real = globalThis.fetch;
  try {
    const sent = [];
    globalThis.fetch = async (url, init) => (sent.push([url, init]), { ok: false, status: 409, json: async () => ({ error: "already", asked: { outcome: "skipped" } }) });
    assert.deepEqual(await postLessonLog({ outcome: "skipped" }), { error: "already", asked: { outcome: "skipped" } });
    assert.equal(sent[0][0], "/lesson-log");
    assert.equal(sent[0][1].headers["Content-Type"], "application/json");
  } finally {
    globalThis.fetch = real;
  }
});

function sampleLearning() {
  return {
    repo: "/r/<mine>",
    shown: 6,
    weeks: [
      { week: "2026-11-16", shown: 3, answered: 2, skipped: 1, coached: 2, named: 3, missed: 4 },
      { week: "2026-11-23", shown: 1, answered: 0, skipped: 1, coached: 0, named: 0, missed: 0 },
      { week: "2026-11-30", shown: 2, answered: 2, skipped: 0, coached: 1, named: 3, missed: 0 },
    ],
    parts: 4,
    never_asked: [
      { kind: "component", language: "javascript", name: "<go>" },
      { kind: "shared", language: "python", name: "helpers.py" },
    ],
    all_repos: { shown: 7, answered: 5, repos: 2 },
    passed_over: 4,
  };
}

test("Am I learning? shows this project's weeks, coaching per answer, parts never asked and the total", () => {
  const html = renderLearning(sampleLearning());
  assert.ok(html.includes(`aria-label="${LEARNING_TITLE}"`));
  assert.ok(html.includes("<strong>6 lessons</strong> in this project: 4 answered, 2 skipped."));
  assert.equal((html.match(/<tr><th scope="row">/g) || []).length, 3, "one table row per week");
  assert.ok(html.includes('<th scope="row">Nov 16</th><td>3</td><td>2</td><td>1</td><td>1.5</td><td>2</td></tr>'), "per answered lesson");
  assert.ok(html.includes('<th scope="row">Nov 23</th><td>1</td><td>0</td><td>1</td><td>–</td><td>–</td></tr>'), "a week of skips has no coaching");
  assert.ok(html.includes("<title>Week of Nov 16: 2 answered</title>"), "each bar says what it is on hover");
  assert.ok(html.includes("<title>Week of Nov 30: 3 named per answer (1 answer)</title>"));
  assert.ok(html.includes("it does not judge right or wrong"), "the offline check's counts are not called scores");
  assert.equal(/right per answer|wrong per answer/i.test(html), false);
  assert.equal((html.match(/<svg class="ov-chart"/g) || []).length, 2);
  assert.ok(html.includes("Parts never asked about (2 of 4)"));
  assert.ok(html.includes("&lt;go&gt;"), "names escaped");
  assert.ok(html.includes("(JavaScript / TypeScript)"), "the language, when both have parts never asked");
  assert.ok(html.includes("/r/&lt;mine&gt;"));
  assert.ok(html.includes("Across all your projects: 7 lessons, 5 answered, in 2 projects."));
  assert.ok(html.includes("4 lines in the log could not be read and were left out."));
  assert.equal(html.includes(NO_LESSONS), false);
});

test("Am I learning? with no lessons says so plainly; a failed read says why", () => {
  const empty = renderLearning({ repo: "/r", shown: 0, weeks: [], parts: 1, never_asked: [{ kind: "component", language: "python", name: "a" }], all_repos: { shown: 0, answered: 0, repos: 0 }, passed_over: 0 });
  assert.ok(empty.includes(`<p class="ov-empty">${esc(NO_LESSONS)}</p>`));
  assert.equal(empty.includes("<svg"), false);
  assert.equal(empty.includes("<table"), false);
  assert.ok(empty.includes("Parts never asked about (1 of 1)"));
  assert.equal(empty.includes("could not be read"), false);
  assert.ok(renderLearning({ ...sampleLearning(), repo: null }).includes("not a git repository"));
  const failed = renderLearning({ error: "could not read the learning log: <x>" });
  assert.ok(failed.includes('role="alert">Could not show it: could not read the learning log: &lt;x&gt;'));
  const garbled = renderLearning({ shown: "6", weeks: "x", never_asked: [null, { name: 3 }], all_repos: null, passed_over: -1 });
  assert.ok(garbled.includes(NO_LESSONS), "fields of the wrong type are read as nothing, never thrown on");
});

test("the header opens Am I learning? where there is a log, reading it afresh; /try/ has no button", async () => {
  const data = samplePythonData();
  assert.equal(renderOverview(data).includes('data-action="open-learning"'), false, "no log to read (/try/)");
  const { root, click } = fakeRoot();
  const replies = [{ ...sampleLearning(), shown: 0, weeks: [] }, sampleLearning()];
  let asked = 0;
  createApp(root, data, undefined, async () => ({}), { get: () => "vibe", set() {} }, undefined, postLessonLog, async () => (asked++, replies.shift()));
  assert.ok(root.innerHTML.includes('data-action="open-learning"'));
  click({ "data-action": "open-learning" });
  assert.ok(root.innerHTML.includes("Reading the log…"));
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(root.innerHTML.includes(NO_LESSONS));
  assert.equal(root.innerHTML.includes("ov-layout"), false, "the view stands alone below the header");
  click({ "data-action": "close-learning" });
  assert.ok(root.innerHTML.includes("ov-layout"));
  click({ "data-action": "open-learning" });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(asked, 2);
  assert.ok(root.innerHTML.includes("<strong>6 lessons</strong>"));
});

test("loadLearning reads /learning.json and keeps the server's reason on a failure", async () => {
  const sent = [];
  const ok = await loadLearning(async (url) => (sent.push(url), { ok: true, json: async () => ({ shown: 0 }) }));
  assert.deepEqual([sent, ok], [["/learning.json"], { shown: 0 }]);
  assert.deepEqual(await loadLearning(async () => ({ ok: false, status: 500, json: async () => ({ error: "no log" }) })), { error: "no log" });
  assert.deepEqual(await loadLearning(async () => { throw new Error("down"); }), { error: "down" });
});

test("a JavaScript component's lesson is found under its own language", () => {
  const data = sampleJsData();
  const html = renderOverview(data, { ...initialState(data), tab: "group:web pages", component: "App" }, lessonTeach());
  assert.ok(html.includes("“What is App for?”"));
  assert.equal(lessonId({ section: "js", component: "App" }), "component:javascript:App");
  assert.equal(lessonId({ section: "py", component: "demo", file: "cli.py" }), null);
  assert.equal(lessonId({ section: "py", shared: "sub/util.py" }), "shared:python:sub/util.py");
  assert.equal(renderComponentLesson(undefined), "");
});

// #9296: a component's lesson offers the other components; picking one asks the teacher endpoint for the
// pair's parsed lesson and shows where they meet, each one's path there, and the two teacher boxes.
test("picking a second component shows the path between them, or says plainly none was found", async () => {
  const data = samplePythonData();
  const teach = lessonTeach();
  teach.lessons.push({ ...teach.lessons[0], id: "component:python:worker", name: "worker" });
  teach.lessons = teach.lessons.map((x) => ({ ...x, language: x.id.split(":")[1] })); // as teach.py writes them
  const fields = { teach_back: "", pair_with: "python:worker" };
  const { root, click } = formRoot(fields);
  const sent = [];
  const pair = {
    id: "pair:python:demo|python:worker", kind: "pair", parts: ["demo", "worker"], meet: "sub/util.py",
    question: "How do demo and worker work together?", vibe_summary: "They meet in <sub/util.py>.", pro_summary: "pro pair",
    check_question: "where?", box_ids: ["cli.py:run:3", "gone.py:x:1"],
    sides: [
      { part: "demo", walk: [{ text: "It starts at run()." }, { text: "run() calls helper()." }] },
      { part: "worker", walk: [] },
    ],
  };
  const replies = { pair, explain: { source: "curriculum", lesson: "Told pair" } };
  createApp(root, data, teach, async (body) => (sent.push(body), replies[body.action]), { get: () => "vibe", set() {} });
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  click({ "data-action": "open-component", "data-component": "demo" });
  let html = root.innerHTML;
  assert.ok(html.includes('<option value="python:worker">worker</option>'), "the other component of the same language is offered");
  assert.equal(html.includes('<option value="python:demo">'), false, "a component is not paired with itself");
  assert.ok(html.includes('<option value="javascript:App">App (JavaScript / TypeScript)</option>'), "another language's component can be picked too");

  click({ "data-action": "pair" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "pair:python:demo|python:worker", action: "pair" });
  html = root.innerHTML;
  assert.ok(html.includes("“How do demo and worker work together?”"));
  assert.ok(html.includes("They meet in &lt;sub/util.py&gt;."), "the answer is escaped");
  assert.ok(html.includes("From demo to sub/util.py"));
  assert.ok(html.includes("<li>run() calls helper().</li>"));
  assert.ok(html.includes("No step-by-step path from worker"), "a side with no walk says so");
  assert.ok(html.includes('data-action="explain" data-question="pair:python:demo|python:worker"'));
  assert.equal(html.includes("What is demo for?"), false, "the pair replaces the component's own lesson");
  assert.ok(html.includes('data-box-id="cli.py:run:3"'), "each box a claim is tied to is drawn as a card");
  assert.equal(html.includes("gone.py"), false, "a box the overview does not have is never drawn");
  assert.ok(renderPairLesson(pair, {}, "pro").includes("pro pair"), "Pro mode shows the Pro summary, crossings and all");

  click({ "data-action": "explain", "data-question": "pair:python:demo|python:worker" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "pair:python:demo|python:worker", action: "explain", style: "analogy" });
  assert.ok(root.innerHTML.includes("Told pair"));

  // Back returns to the component; picking the same part again reuses the answer instead of asking twice.
  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes("What is demo for?"));
  const asked = sent.length;
  click({ "data-action": "pair" });
  assert.equal(sent.length, asked);
  assert.ok(root.innerHTML.includes("Told pair"), "the pair's lesson is kept");

  // None found: the lesson says so in plain words and draws no path.
  const none = renderPairLesson({ ...pair, meet: "", sides: [], vibe_summary: "Meet Your Code found no parsed path between demo and worker." });
  assert.ok(none.includes("found no parsed path"));
  assert.equal(none.includes("ov-walk-steps"), false);
  assert.ok(renderPairLesson({ error: "unknown pair" }).includes("Could not find the path: unknown pair"));
  assert.equal(lessonId({ section: "py", component: "demo", pair: "python:worker" }), "pair:python:demo|python:worker");
});

test("postTeacher sends same-site JSON and turns every failure into a plain error", async () => {
  const real = globalThis.fetch;
  const calls = [];
  const reply = (status, body) => async (url, opts) => {
    calls.push({ url, opts });
    return { ok: status < 400, status, json: async () => (body instanceof Error ? Promise.reject(body) : body) };
  };
  try {
    globalThis.fetch = reply(200, { lesson: "ok" });
    assert.deepEqual(await postTeacher({ action: "explain" }), { lesson: "ok" });
    assert.equal(calls[0].url, "/teacher");
    assert.equal(calls[0].opts.headers["Content-Type"], "application/json");
    globalThis.fetch = reply(400, { error: "unknown question" });
    assert.deepEqual(await postTeacher({}), { error: "unknown question" });
    globalThis.fetch = reply(500, new Error("not json"));
    assert.deepEqual(await postTeacher({}), { error: "Server returned HTTP 500" });
    globalThis.fetch = reply(403, { error: { nested: true } });
    assert.deepEqual(await postTeacher({}), { error: "Server returned HTTP 403" });
    globalThis.fetch = reply(200, "a string");
    assert.deepEqual(await postTeacher({}), { error: "the server sent no answer" });
    globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
    assert.deepEqual(await postTeacher({}), { error: "Failed to fetch" });
  } finally {
    globalThis.fetch = real;
  }
});

test("a verdict shows only when the model judged it; anything else reads as unchecked", () => {
  for (const result of [
    { source: "curriculum", verdict: "solid", what_the_code_does: "x" },
    { source: "model", verdict: "constructor", what_the_code_does: "x" },
    { source: "model", verdict: "toString", what_the_code_does: "x" },
  ]) {
    const html = renderCheck(result);
    assert.match(html, /can't tell whether your explanation is right/, JSON.stringify(result));
    assert.doesNotMatch(html, /judged|function/, JSON.stringify(result));
  }
});

test("the Vibe/Pro switch changes the answer and default style, and the choice is remembered", () => {
  const data = samplePythonData();
  const teach = sampleTeach();
  teach.questions[0].pro_summary = "1 parser-proven environment touch; literal keys: <API_KEY>.";
  let saved = "vibe";
  const store = { get: () => saved, set: (m) => (saved = m) };
  const { root, click } = fakeRoot();
  createApp(root, data, teach, async () => ({}), store);
  click({ "data-action": "select-question", "data-question": "secrets" });
  let html = root.innerHTML;
  assert.ok(html.includes('data-mode="vibe" aria-pressed="true"'));
  assert.ok(html.includes("referencing API_KEY") && html.includes("The idea:"));
  assert.ok(html.includes(">Explain it a different way</button>"));
  assert.equal(html.includes("<select"), false);

  click({ "data-action": "set-mode", "data-mode": "pro" });
  html = root.innerHTML;
  assert.equal(saved, "pro");
  assert.ok(html.includes('data-mode="pro" aria-pressed="true"'));
  assert.ok(html.includes("literal keys: &lt;API_KEY&gt;."));
  assert.equal(html.includes("The idea:"), false);
  assert.ok(html.includes(">Explain it a different way</button>"));

  // A new visit opens in the remembered mode; an unknown value falls back to vibe.
  const again = fakeRoot();
  createApp(again.root, data, teach, async () => ({}), store);
  assert.ok(again.root.innerHTML.includes('data-mode="pro" aria-pressed="true"'));
  click({ "data-action": "set-mode", "data-mode": "<evil>" });
  assert.equal(saved, "vibe");
});

test("the mode is saved under the meet-your-code key", () => {
  const real = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const items = new Map();
  const fake = { getItem: (k) => (items.has(k) ? items.get(k) : null), setItem: (k, v) => items.set(k, String(v)) };
  try {
    Object.defineProperty(globalThis, "localStorage", { configurable: true, get: () => fake });
    modeStore.set("pro");
    assert.deepEqual([...items], [["meet-your-code-mode", "pro"]]);
    assert.equal(modeStore.get(), "pro");
  } finally {
    if (real) Object.defineProperty(globalThis, "localStorage", real);
    else delete globalThis.localStorage;
  }
});

test("the remembered mode survives storage that throws or is missing", () => {
  const real = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  try {
    Object.defineProperty(globalThis, "localStorage", { configurable: true, get() { throw new Error("blocked"); } });
    assert.equal(modeStore.get(), "vibe");
    modeStore.set("pro"); // does not throw
  } finally {
    if (real) Object.defineProperty(globalThis, "localStorage", real);
    else delete globalThis.localStorage;
  }
});

test("a lesson and a check never print the same words twice", () => {
  const lesson = renderLesson({ source: "curriculum", lesson: "A courier across town. More.", analogy: "A courier across town." });
  assert.equal(lesson.split("A courier across town.").length - 1, 1);
  const answer = "It reads API_KEY.";
  const check = renderCheck({ verdict: "not_checked", what_the_code_does: answer }, answer);
  assert.ok(check.includes("Compare your words with the answer above."));
  assert.equal(check.includes(answer), false);
  const pro = renderCheck({ verdict: "not_checked", what_the_code_does: answer }, "1 env touch");
  assert.ok(pro.includes(answer), "a different answer on the page still gets the code's words");
});

test("a question pointing at many functions shows the first few and says how many are marked", () => {
  const data = samplePythonData();
  const teach = sampleTeach();
  const many = Array.from({ length: CARDS_SHOWN + 3 }, (_, i) => `f.py:f${i}:${i + 1}`);
  for (const id of many) data.boxes[id] = { id, file: "f.py", name: `f${id.split(":")[1]}()`, lines: [1, 2] };
  teach.questions[0].box_ids = [...many, many[0]];
  const { root, click } = fakeRoot();
  createApp(root, data, teach, async () => ({}), { get: () => "vibe", set() {} });
  click({ "data-action": "select-question", "data-question": "secrets" });
  assert.equal(root.innerHTML.split('class="ov-fn-card ov-lit"').length - 1, CARDS_SHOWN);
  assert.ok(root.innerHTML.includes(`Showing ${CARDS_SHOWN} of ${CARDS_SHOWN + 3}. All ${CARDS_SHOWN + 3} stay marked`));
});

test("no questions packet draws no panel, and a failed one says so", () => {
  const data = samplePythonData();
  assert.equal(renderOverview(data).includes(esc(QUESTIONS_TITLE)), false);
  const failed = renderOverview(data, initialState(data), { error: "<HTTP 500>" });
  assert.ok(failed.includes("Could not load the questions: &lt;HTTP 500&gt;"));
  assert.ok(failed.includes('role="alert"'));
});

test("every question renders two chalk SVG pictures from parsed facts, proves arrows, and escapes HTML", () => {
  const twoPics = (html) =>
    html.includes('data-pic="path"') &&
    html.includes('data-pic="simple"') &&
    html.includes("Picture 1 · The path the data takes") &&
    html.includes("Picture 2 · The answer drawn simply") &&
    (html.match(/<svg viewBox="0 0 360 184"/g) || []).length === 2;

  const secretsVis = renderQuestionVisual({
    id: "secrets",
    counts: { total: 2, named_keys: 1, dynamic_keys: 1 },
    named_keys: ["<API_SECRET>"],
    box_ids: ["a.py:f:1"],
    path: { entries: ["<cli>"], keys: ["<API_SECRET>"], boxes: ["<read_key()>"], lead_key: "<API_SECRET>", lead_how: "read" },
  });
  assert.ok(twoPics(secretsVis));
  assert.ok(secretsVis.includes("M165 48 L195 48"), "ordinary env read points OS / .env -> code");
  assert.ok(secretsVis.includes("&lt;API_SECRET&gt;") && secretsVis.includes("&lt;cli&gt;") && secretsVis.includes("&lt;read_key()&gt;") && secretsVis.includes("+1 dynamic"));
  assert.equal(secretsVis.includes("<API_SECRET>") || secretsVis.includes("<cli>"), false);

  // Environment mutations (`set`, `default`, `write`, `remove`) reverse the arrow (`code -> OS / .env`); `check` draws a dashed check line.
  for (const how of ["set", "default", "write", "remove"]) {
    const mutVis = renderQuestionVisual({
      id: "secrets",
      counts: { total: 1, named_keys: 1, dynamic_keys: 0 },
      box_ids: ["a.py:f:1"],
      path: { entries: ["cli"], keys: ["FLAG"], boxes: ["set_flag()"], lead_key: "FLAG", lead_how: how },
    });
    assert.ok(mutVis.includes("M195 48 L165 48"), `${how} points code -> OS / .env`);
    assert.equal(mutVis.includes("M165 48 L195 48"), false);
  }
  const checkVis = renderQuestionVisual({
    id: "secrets",
    counts: { total: 1, named_keys: 1, dynamic_keys: 0 },
    box_ids: ["a.py:f:1"],
    path: { entries: [], keys: ["FLAG"], boxes: ["has_flag()"], lead_key: "FLAG", lead_how: "check" },
  });
  assert.ok(checkVis.includes('stroke-dasharray="4 3"') && checkVis.includes("checks FLAG"));

  const netVis = renderQuestionVisual({
    id: "network_failures",
    counts: { total: 5, caught: 3, uncaught: 2, unknown_catch: 1, no_timeout: 1 },
    path: { entries: ["<srv>"], boxes: ["<send()>"], targets: ["<api.test>"] },
  });
  assert.ok(twoPics(netVis));
  assert.ok(netVis.includes("Inside a try block") && netVis.includes("No local try block") && netVis.includes("No timeout set"));
  assert.ok(netVis.includes("&lt;srv&gt;") && netVis.includes("&lt;send()&gt;") && netVis.includes("&lt;api.test&gt;"));
  assert.ok(netVis.includes("1 call has no static try/catch proof"));

  // Unproven paths draw 0 yellow chalk arrows (`stroke="#f3df86"`), while a proven write path names its exact `beta -> save_beta()` pair.
  const unprovenFlow = renderQuestionVisual({
    id: "data_and_writes",
    counts: { entry_components: 2, input_boxes: 1, write_boxes: 3, model_boxes: 1 },
    path: { entries: ["alpha", "beta"], inputs: ["ask()"], writes: ["save()"], models: ["ai()"], input_entry: "", write_entry: "", model_entry: "" },
  });
  assert.ok(twoPics(unprovenFlow));
  assert.ok(unprovenFlow.includes("Front doors") && unprovenFlow.includes("Write-marked functions") && unprovenFlow.includes("Function that calls an AI model"));
  assert.ok(unprovenFlow.includes("ask() (unreached)") && unprovenFlow.includes("save() (unreached)") && unprovenFlow.includes("ai() (unreached)"));
  assert.equal((unprovenFlow.match(/stroke="#f3df86" stroke-width="2\.3"/g) || []).length, 0);

  const provenFlow = renderQuestionVisual({
    id: "data_and_writes",
    counts: { entry_components: 2, input_boxes: 0, write_boxes: 4, model_boxes: 0 },
    path: { entries: ["alpha", "beta"], inputs: [], writes: ["save_beta()", "u1()"], models: [], input_entry: "", write_entry: "beta", model_entry: "" },
  });
  assert.equal((provenFlow.match(/stroke="#f3df86" stroke-width="2\.3"/g) || []).length, 1);
  assert.ok(provenFlow.includes("beta → save_beta()") && provenFlow.includes("Proven call paths: beta &rarr; save_beta()."));
  assert.equal(provenFlow.includes("alpha →") || provenFlow.includes("alpha &rarr;"), false);

  const libVis = renderQuestionVisual({
    id: "libraries",
    counts: { runtime: 2, dev: 1, unreadable_manifests: 1, not_read_declarations: 2 },
    items: [{ name: "<flask>", dev: false, summary: "Web <framework>" }],
    path: { manifests: ["<pyproject.toml>"], runtime_names: ["<flask>"], dev_names: ["<ruff>"] },
  });
  assert.ok(twoPics(libVis));
  assert.ok(libVis.includes("&lt;flask&gt;") && libVis.includes("&lt;ruff&gt;") && libVis.includes("&lt;pyproject.toml&gt;") && libVis.includes("Web &lt;framework&gt;"));
  assert.ok(libVis.includes("1 unreadable manifest, 2 unread declarations"));

  const archVis = renderQuestionVisual({
    id: "architecture",
    counts: { files: 6, boxes: 12, components: 4, shared_files: 2, no_path_found: 3 },
    path: { entry_names: ["<main>"], shared_names: ["<util.py>"], unreached_names: ["<orphan()>"] },
  });
  assert.ok(twoPics(archVis));
  assert.ok(archVis.includes("Main components") && archVis.includes("Shared helper files") && archVis.includes("No proven entry path"));
  assert.ok(archVis.includes("&lt;main&gt;") && archVis.includes("&lt;util.py&gt;") && archVis.includes("&lt;orphan()&gt;"));

  // More than 8 packages: the shelf says how many it left out.
  const many = renderQuestionVisual({ id: "libraries", counts: { runtime: 10, dev: 0 }, items: Array.from({ length: 10 }, (_, i) => ({ name: `p${i}` })) });
  assert.ok(many.includes("+2 more"));

  // Multi-sentence vibe answers split into a chalkboard headline + bullet list; Vibe function cards hide Expert syntax.
  const data = samplePythonData();
  const teach = sampleTeach();
  teach.questions[0].vibe_summary = "First short sentence. Second clear fact. Third helpful point.";
  const html = renderOverview(data, { ...initialState(data), question: "secrets", mode: "vibe" }, teach, new Set(["cli.py:run:3"]));
  assert.ok(html.includes('class="ov-board"') && html.includes('class="ov-ans-lead"'));
  assert.ok(html.includes("<li>Second clear fact.</li>"));
  const box = data.boxes["cli.py:run:3"];
  assert.equal(renderFunctionCard(box, data.boxes, "", "vibe").includes("Expert:"), false);
  assert.ok(renderFunctionCard(box, data.boxes, "", "pro").includes("Expert:"));
});

test("esc escapes HTML characters and safeUrl rejects non-http(s) URLs", () => {
  assert.equal(esc('<script>alert("x")&\'</script>'), "&lt;script&gt;alert(&quot;x&quot;)&amp;&#39;&lt;/script&gt;");
  assert.equal(safeUrl("https://pypi.org/project/click/"), "https://pypi.org/project/click/");
  assert.equal(safeUrl("javascript:alert(1)"), "");
  assert.equal(safeUrl("data:text/html,<h1>x</h1>"), "");
  assert.equal(safeUrl(null), "");
});

test("dynamic text is HTML-escaped across header, notices, functions, and packages", () => {
  const data = samplePythonData();
  data.project = '<img src=x onerror="alert(1)">';
  data.skipped = ["<bad-dir>"];
  data.not_read = ["<x>.py: why"];
  data.js_error = "<js-boom>";
  data.packages_unreadable = ["<p>.json"];
  data.boxes["cli.py:run:3"].plain = ["Uses <script>bad()</script> safely."];
  data.packages.push({ name: "<b>evil</b>", spec: "<1.0", registry: "pypi", url: "javascript:alert(1)", dev: false, tags: ["<t>"] });
  const html = renderOverview(data, { ...initialState(data), component: "demo", file: "cli.py" });
  for (const raw of ["<img src=x", "<script>bad()", "<b>evil</b>", "javascript:alert(1)", "<bad-dir>", "<x>.py", "<js-boom>", "<p>.json", "<t>"]) {
    assert.equal(html.includes(raw), false, raw);
  }
  assert.ok(html.includes("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"));
  assert.ok(html.includes("Uses &lt;script&gt;bad()&lt;/script&gt; safely."));
});

test("a Python component opens to its files, and a file to that component's functions in it", () => {
  const data = samplePythonData();
  const { root, click } = fakeRoot();
  createApp(root, data);
  // The first screen is the groups, not any group's components.
  assert.ok(root.innerHTML.includes('data-action="select-tab" data-tab="group:commands"'));
  assert.ok(root.innerHTML.includes("1 component"));
  assert.equal(root.innerHTML.includes('data-action="open-component"'), false);
  assert.ok(root.innerHTML.includes("Folders left out (2)."));
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  assert.ok(root.innerHTML.includes('data-action="open-component" data-component="demo"'));

  click({ "data-action": "open-component", "data-component": "demo" });
  assert.ok(root.innerHTML.includes("console script demo = cli:run"));
  assert.ok(root.innerHTML.includes('data-action="open-file" data-file="cli.py"'));
  assert.equal(root.innerHTML.includes("ov-fn-card"), false, "functions wait for a file to be opened");

  click({ "data-action": "open-file", "data-file": "cli.py" });
  const html = root.innerHTML;
  assert.ok(html.includes('data-box-id="cli.py:run:3"'));
  assert.ok(html.includes("entry point"));
  assert.ok(html.includes("Security: 1 thing to know"));
  assert.ok(html.includes("shared_helper() (sub/util.py)"));
  assert.ok(html.includes("def run():"));

  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes('data-file="cli.py"'), "back from a file is the component");
  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes('data-component="demo"'), "back from a component is its group");
  click({ "data-action": "back" });
  assert.equal(root.innerHTML.includes('data-component="demo"'), false, "back from a group is the groups");

  click({ "data-action": "select-tab", "data-tab": "group:scripts" });
  assert.ok(root.innerHTML.includes('data-component="worker"'));
});

test("no_path_found uses the honest label and soft hint and never says dead or unreached", () => {
  const data = samplePythonData();
  const html = renderOverview(data, { ...initialState(data), tab: "no_path_found" });
  assert.ok(html.includes(NO_PATH_LABEL));
  assert.ok(html.includes(NO_PATH_HINT));
  assert.ok(html.includes("orphan_fn()"));
  assert.equal(/\bdead\b|\bunreached\b/i.test(html), false);
});

test("shared helpers list and open with which components use each helper", () => {
  const data = samplePythonData();
  const state = initialState(data);
  assert.ok(renderOverview(data, { ...state, tab: "shared" }).includes("Used by: demo, worker"));
  const detail = renderOverview(data, { ...state, tab: "shared", shared: "sub/util.py" });
  assert.ok(detail.includes("demo: reached from run()"));
  assert.ok(detail.includes("worker: reached from main()"));
});

test("a JavaScript project opens on its components, with the same component, file, function path", () => {
  const data = sampleJsData();
  const { root, click } = fakeRoot();
  createApp(root, data);
  assert.ok(root.innerHTML.includes("JavaScript / TypeScript"));
  click({ "data-action": "select-tab", "data-tab": "group:web pages" });
  assert.ok(root.innerHTML.includes('data-component="App"'));
  click({ "data-action": "open-component", "data-component": "App" });
  assert.ok(root.innerHTML.includes('data-file="src/util.ts"'));
  click({ "data-action": "open-file", "data-file": "src/util.ts" });
  assert.ok(root.innerHTML.includes("reached from greet()"));
  assert.equal(root.innerHTML.includes('data-box-id="src/app.tsx:greet:3"'), false);
});

test("a JavaScript shared helper names the components that use it", () => {
  const data = sampleJsData();
  data.js_components.shared = [
    { name: "util.ts", file: "src/util.ts", used_by: ["App", "Cli"], members: [{ id: "src/util.ts:formatName:1", name: "formatName()", used_by: ["App", "Cli"] }] },
  ];
  const html = renderOverview(data, { ...initialState(data), tab: "shared", shared: "src/util.ts" });
  assert.ok(html.includes("used by App, Cli"));
  assert.equal(/\b0: /.test(html), false);
});

test("a mixed project switches between its Python and JavaScript components", () => {
  const data = { ...samplePythonData(), js_components: sampleJsData().js_components };
  Object.assign(data.boxes, sampleJsData().boxes);
  const { root, click } = fakeRoot();
  createApp(root, data);
  assert.ok(root.innerHTML.includes("Python + JavaScript / TypeScript"));
  assert.ok(root.innerHTML.includes('data-action="select-section" data-section="js"'));
  assert.ok(root.innerHTML.includes('data-tab="group:commands"'));
  click({ "data-action": "select-section", "data-section": "js" });
  assert.ok(root.innerHTML.includes('data-tab="group:web pages"'));
  assert.equal(root.innerHTML.includes('data-tab="group:commands"'), false);
  click({ "data-action": "select-tab", "data-tab": "group:web pages" });
  assert.ok(root.innerHTML.includes('data-component="App"'));
});

test("what was not read is shown: unparsed files, a JavaScript reader failure, unreadable manifests", () => {
  const data = samplePythonData();
  data.not_read = ["broken.py: Python does not accept it"];
  data.js_error = "web: no parseable JavaScript/TypeScript files to chart";
  data.packages_unreadable = ["package.json"];
  const html = renderOverview(data);
  assert.ok(html.includes("Files Meet Your Code could not read (1).</strong> <span>What they do is left out of the chart and the lessons.</span>"));
  assert.ok(html.includes("broken.py: Python does not accept it"));
  assert.ok(html.includes("JavaScript / TypeScript was not charted.</strong> <span>The chart and the lessons leave that code out.</span>"));
  assert.ok(html.includes("web: no parseable JavaScript/TypeScript files to chart"));
  assert.ok(html.includes("<strong>Could not read:</strong> package.json"));
  data.components.entries_reaching_nothing = ["python setup.py"];
  data.components.not_proven = ["app.get route in web.py: an app or router made in this file"];
  const diag = renderOverview(data);
  assert.ok(diag.includes("Python: ways to run code with nothing to draw (1)."));
  assert.ok(diag.includes("python setup.py"));
  assert.ok(diag.includes("Python: possible starting points left out (1)."));
  const clean = renderHeader({ ...samplePythonData(), skipped: [] });
  assert.equal(/Folders left out|could not read|not charted/i.test(clean), false);
});

test("each first-screen notice says what it is and whether it matters, with the exact list folded (#9400)", () => {
  // Rosa's first screen on taxonomy: one page whose code is no function of the project.
  const taxonomy = { ...sampleJsData(), skipped: [] };
  taxonomy.js_components = { ...taxonomy.js_components, entries_reaching_nothing: ["web page pages/api/auth/[...nextauth].ts"], not_proven: [] };
  const rosa = renderHeader(taxonomy);
  assert.ok(rosa.includes(
    '<strong>JavaScript / TypeScript: ways to run code with nothing to draw (1).</strong> <span>Each of these is a way to run code (a page, command or script), ' +
      "but Meet Your Code found no function of yours that it calls by name, so the chart has nothing to draw here. " +
      'This is a gap in the chart, not a fault found in your code.</span><details class="ov-notice-list"><summary>Show it</summary>' +
      '<ul class="ov-detail-list"><li class="mono">web page pages/api/auth/[...nextauth].ts</li></ul></details>'
  ), rosa);
  // Dev's microblog: three commands the reader could not confirm, behind one line and a closed fold.
  const microblog = { ...samplePythonData(), skipped: [] };
  microblog.components = { ...microblog.components, entries_reaching_nothing: [], not_proven: ["init", "update", "compile"].map(
    (fn) => `@translate().command on ${fn}() in app/cli.py: translate() is not proven to be a click group`) };
  const dev = renderHeader(microblog);
  assert.ok(dev.includes(
    "<strong>Python: possible starting points left out (3).</strong> <span>This looks like a page, command or script, but Meet Your Code " +
      "could not confirm it, so it is not in the chart. This is a gap in the chart, not a fault found in your code.</span>" +
      '<details class="ov-notice-list"><summary>Show all 3</summary>'
  ), dev);
  assert.ok(dev.indexOf("not a fault") < dev.indexOf("@translate().command"), "the meaning comes before the list");
  // Every notice folds its list, closed, and no title uses the old words.
  const all = renderHeader({ ...samplePythonData(), not_read: ["a.py: Python does not accept it"], js_error: "web: <x>" });
  assert.equal(/<details[^>]*\bopen\b/.test(all + rosa + dev), false, "folded by default");
  for (const html of [all, rosa, dev]) {
    assert.equal(/entry point|charted function|could not prove|parser/i.test(html), false, html);
  }
  assert.ok(all.includes('<summary>Why</summary><p class="mono">web: &lt;x&gt;</p>'));
  assert.ok(all.includes("<strong>Folders left out (2).</strong> <span>Tests, installed packages and build output are not charted"));
});

test("the packages panel says what it lists, links each package, and tags its section", () => {
  const html = renderPackages([
    ...samplePythonData().packages,
    { name: "fsevents", spec: "^2", registry: "npm", url: "https://www.npmjs.com/package/fsevents", dev: false, tags: ["optional"] },
  ]);
  assert.ok(html.includes(PACKAGES_TITLE));
  assert.equal(PACKAGES_TITLE, "Packages this project declares");
  assert.equal(/installed/i.test(html), false);
  assert.ok(html.includes('href="https://pypi.org/project/click/" target="_blank" rel="noopener noreferrer"'));
  assert.ok(html.includes('<span class="ov-tag-dev">dev</span>'));
  assert.ok(html.includes('<span class="ov-tag-reg">optional</span>'));
  assert.ok(renderPackages([], [], []).includes("No pyproject.toml, requirements.txt or package.json found."));
  assert.ok(renderPackages([], [], ["package.json"]).includes("No packages declared there."));
  assert.equal(renderPackages([], ["pyproject.toml"], []).includes("No packages declared"), false);
  const named = renderPackages([], [], ["pyproject.toml", "package.json"], ["requirements.txt: -r base.txt"]);
  assert.ok(named.includes("From pyproject.toml, package.json in the project folder only."));
  assert.ok(named.includes("Declared there but not read (1).</strong> <span>These lines point to more packages"));
  assert.ok(named.includes("requirements.txt: -r base.txt"));
  const bare = renderPackages([{ name: "left-pad", spec: "1", registry: "npm", url: "https://www.npmjs.com/package/left-pad", dev: false }]);
  assert.equal(/undefined|null|pkg-summary/.test(bare), false, "a package with no summary shows none");
});

// The whole path a person takes: `meet-your-code DIR` prints an address, the page opens on the components,
// and a click goes component -> file -> function. Headless; no window opens.
test("meet-your-code DIR serves the overview, and a click walks component, file, function", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-overview-"));
  mkdirSync(join(dir, "pkg"));
  writeFileSync(join(dir, "pkg", "__init__.py"), "");
  writeFileSync(join(dir, "pkg", "util.py"), "def helper():\n    return 1\n");
  writeFileSync(join(dir, "run.py"), 'from pkg.util import helper\n\ndef main():\n    return helper()\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "broken.py"), "def oops(:\n");
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch();
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(await address);
    await page.locator('[data-tab="group:scripts"]').click();
    await page.locator('[data-component="run"]').click();
    await page.locator('[data-file="pkg/util.py"]').click();
    await page.locator('[data-box-id="pkg/util.py:helper:1"]').waitFor();
    // #9400: the notice says what it means; the file list waits in a closed fold until asked for.
    const header = page.locator("header");
    assert.match(await header.innerText(), /Files Meet Your Code could not read \(1\)\.\s+What they do is left out of the chart and the lessons\./);
    assert.equal((await header.innerText()).includes("broken.py"), false);
    await header.locator("summary", { hasText: "Show it" }).click();
    assert.ok((await header.innerText()).includes("broken.py"));
    assert.ok(err.includes("could not read broken.py"), err);
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// A React project: the mounted App is the way in, and a component nothing renders sits under no path
// found, never as a way in. Headless; no window opens.
test("meet-your-code DIR on a React project lists an unrendered component under no path found", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-react-"));
  mkdirSync(join(dir, "src"));
  writeFileSync(join(dir, "package.json"), '{"name":"demo"}');
  writeFileSync(join(dir, "src", "Experience.tsx"), "export function Experience() { return <section/>; }\n");
  writeFileSync(join(dir, "src", "Hero.tsx"), "export function Hero() { return <h1/>; }\n");
  writeFileSync(join(dir, "src", "main.tsx"), "import { createRoot } from 'react-dom/client';\nimport { Hero } from './Hero';\nfunction App() { return <Hero/>; }\ncreateRoot(document.getElementById('root')!).render(<App/>);\n");
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch();
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(await address);
    await page.locator('[data-tab="group:web pages"]').first().click();
    const ways = await page.locator("main, body").first().innerText();
    assert.ok(!ways.includes("Experience"), "Experience must not be a way in");
    await page.locator('[data-component="main"]').click();
    await page.locator('[data-file="src/Hero.tsx"]').waitFor();
    await page.goto(await address);
    await page.locator('[data-tab="no_path_found"]').first().click();
    await page.getByText("Experience", { exact: false }).first().waitFor();
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// The questions panel in a real browser: a question opens and lights the function it points at.
// Headless; no window opens.
test("meet-your-code DIR shows the questions you'll be asked, and one lights its function", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-questions-"));
  writeFileSync(join(dir, "run.py"), 'import os\n\ndef main():\n    return os.environ.get("API_KEY")\n\nif __name__ == "__main__":\n    main()\n');
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL; // the default: no model is ever called
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(await address);
    await page.getByRole("complementary", { name: QUESTIONS_TITLE }).waitFor();
    await page.locator('[data-question="secrets"]').click();
    const card = page.locator('.ov-fn-card.ov-lit[data-box-id="run.py:main:3"]');
    await card.waitFor();
    assert.ok((await page.locator(".ov-answer").innerText()).includes("API_KEY"));
    assert.equal(await page.locator('select[name="style"]').count(), 0);
    const seenBrowserLessons = [];
    for (let i = 0; i < 5; i += 1) {
      await page.locator('[data-action="explain"]').click();
      await page.locator(".ov-lesson").waitFor();
      seenBrowserLessons.push(await page.locator(".ov-lesson").innerText());
    }
    assert.equal(new Set(seenBrowserLessons).size, 5, "five presses in a real browser give five distinct explanations");
    assert.ok(seenBrowserLessons[0].includes("Written by Meet Your Code"));
    await page.locator("#ov-teach-back").fill("main does not read API_KEY at all");
    await page.locator('[data-action="teach-back"]').click();
    const check = page.locator('.ov-check[data-verdict="not_checked"]');
    await check.waitFor();
    const said = await check.innerText();
    assert.ok(said.includes("can't tell whether your explanation is right"), said);
    assert.doesNotMatch(said, /got these right|Spot on|correct/i);
    // #9297, #9492: what the answer named is tied to the place the parser found it, said in words.
    assert.match(said, /, in run\.py\./);
    assert.doesNotMatch(said, /lines? \d+/);
    await page.locator('[data-action="back"]').click();
    assert.equal(await page.locator('[data-question="secrets"]').getAttribute("aria-pressed"), "false");
    await page.locator('[data-action="set-mode"][data-mode="pro"]').click();
    await page.reload();
    await page.locator('[data-mode="pro"][aria-pressed="true"]').waitFor();
    await page.locator('[data-question="secrets"]').click();
    assert.ok((await page.locator('.ov-answer[data-mode="pro"]').innerText()).includes("API_KEY"));
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// #9295 in a real browser, with no AI connected: a component opens its own lesson, the button gives five
// angles, practice is never judged, and the page has no sideways scroll on a phone or a laptop.
test("meet-your-code DIR opens a lesson for a component, offline, at phone and laptop width", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-lesson-"));
  writeFileSync(
    join(dir, "run.py"),
    'import os\n\ndef main():\n    return save(os.environ.get("OUT_DIR"))\n\ndef save(folder):\n    with open(folder, "w") as f:\n        f.write("x")\n\nif __name__ == "__main__":\n    main()\n'
  );
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL; // the default: no model is ever called
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    for (const width of [375, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(await address);
      await page.locator('[data-tab="group:scripts"]').click();
      await page.locator('[data-component="run"]').click();
      const lesson = page.locator(".ov-component-lesson");
      await lesson.waitFor();
      const steps = await lesson.locator(".ov-walk-steps li").allInnerTexts();
      assert.deepEqual(steps, [
        "It starts at main(), an entry function of run, at lines 3-4 of run.py. main() reads OUT_DIR from the environment.",
        "main() calls save(), at lines 6-8 of run.py. save() writes or changes files.",
      ]);
      const seen = [];
      for (let i = 0; i < 5; i += 1) {
        await lesson.locator('[data-action="explain"]').click();
        await page.locator(".ov-lesson").waitFor();
        seen.push(await page.locator(".ov-lesson").innerText());
      }
      assert.equal(new Set(seen).size, 5, "five presses give five different explanations");
      assert.ok(seen[0].includes("Written by Meet Your Code"));
      await page.locator("#ov-teach-back").fill("main never calls save");
      await page.locator('[data-action="teach-back"]').click();
      const check = page.locator('.ov-check[data-verdict="not_checked"]');
      await check.waitFor();
      assert.doesNotMatch(await check.innerText(), /got these facts right|correct/i);
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.equal(sideways, 0, `no horizontal scroll at ${width}px`);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// #9296 in a real browser, with no AI connected: two components that share a helper show where they meet,
// each one's path there and what each call hands over; an unrelated one says no path was found.
test("meet-your-code DIR shows how two components work together, offline, at phone and laptop width", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-pair-"));
  writeFileSync(join(dir, "helper.py"), 'def save(folder: str) -> str:\n    with open(folder, "w") as f:\n        f.write("x")\n    return folder\n');
  writeFileSync(join(dir, "a.py"), 'from helper import save\n\ndef main():\n    path = "a.txt"\n    return save(path)\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "b.py"), 'from helper import save\n\ndef run():\n    kept = save("b.txt")\n    return kept\n\nif __name__ == "__main__":\n    run()\n');
  writeFileSync(join(dir, "c.py"), 'def alone():\n    return 1\n\nif __name__ == "__main__":\n    alone()\n');
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL; // the default: no model is ever called
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    for (const width of [375, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(await address);
      await page.locator('[data-tab="group:scripts"]').click();
      await page.locator('[data-component="a"]').click();
      await page.locator("#ov-pair-with").selectOption("python:b");
      await page.locator('[data-action="pair"]').click();
      const lesson = page.locator(".ov-component-lesson");
      await lesson.locator("h2", { hasText: "How do a and b work together?" }).waitFor();
      const answer = await lesson.locator(".ov-answer").first().innerText();
      assert.ok(answer.includes("they meet in the shared helper file helper.py"), answer);
      assert.ok(answer.includes("a crosses in where main(), at lines 3-5 of a.py, calls save()."), answer);
      assert.ok(answer.includes("b crosses in where run(), at lines 3-5 of b.py, calls save()."), answer);
      assert.ok(answer.includes("save() is written to take folder: str and give back str."), answer);
      // Each box a claim is tied to is on the page as a card.
      for (const id of ["a.py:main:3", "b.py:run:3", "helper.py:save:1"]) {
        assert.equal(await page.locator(`.ov-fn-card[data-box-id="${id}"]`).count(), 1, id);
      }
      assert.deepEqual(await lesson.locator(".ov-walk-steps li").allInnerTexts(), [
        "It starts at main(), an entry function of a, at lines 3-5 of a.py.",
        "main() calls save(), at lines 1-4 of helper.py. save() writes or changes files.",
        "It starts at run(), an entry function of b, at lines 3-5 of b.py.",
        "run() calls save(), at lines 1-4 of helper.py. save() writes or changes files.",
      ]);
      const seen = [];
      for (let i = 0; i < 5; i += 1) {
        await lesson.locator('[data-action="explain"]').click();
        await page.locator(".ov-lesson").waitFor();
        seen.push(await page.locator(".ov-lesson").innerText());
      }
      assert.equal(new Set(seen).size, 5, "five presses give five different explanations");
      await page.locator("#ov-teach-back").fill("a hands save a folder and so does b");
      await page.locator('[data-action="teach-back"]').click();
      await page.locator('.ov-check[data-verdict="not_checked"]').waitFor();
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.equal(sideways, 0, `no horizontal scroll at ${width}px`);
      // Pro mode keeps the crossings and what passes in.
      await page.locator('[data-action="set-mode"][data-mode="pro"]').click();
      const pro = await lesson.locator('.ov-answer[data-mode="pro"]').innerText();
      assert.ok(pro.includes("main() -> save() at lines 3-5 of a.py, takes (folder: str) -> str"), pro);
      await page.locator('[data-action="set-mode"][data-mode="vibe"]').click();
      await page.locator('[data-action="back"]').click();
      await page.locator("#ov-pair-with").selectOption("python:c");
      await page.locator('[data-action="pair"]').click();
      await lesson.locator("h2", { hasText: "How do a and c work together?" }).waitFor();
      assert.ok((await lesson.locator(".ov-answer").first().innerText()).includes("Meet Your Code found no parsed path between a and c"));
      assert.equal(await lesson.locator(".ov-walk-steps").count(), 0);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// #9326 in a real browser, with no AI connected: the page the post-merge hook opens teaches that merge first.
test("meet-your-code DIR?from&to opens on what the merge changed, at phone and laptop width", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-merge-"));
  const git = (...args) => execFileSync("git", args, { cwd: dir, env: { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" } }).toString().trim();
  const commit = (message) => (git("add", "-A"), git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message), git("rev-parse", "HEAD"));
  git("init", "-q");
  writeFileSync(join(dir, "a.py"), 'def main():\n    return 1\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "b.py"), 'def run():\n    return 2\n\nif __name__ == "__main__":\n    run()\n');
  writeFileSync(join(dir, "notes.txt"), "x\n");
  const from = commit("first");
  writeFileSync(join(dir, "a.py"), 'def main():\n    return 3\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "notes.txt"), "y\n");
  const to = commit("feat: Return three from a");
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL;
  const home = mkdtempSync(join(tmpdir(), "myc-home-"));
  offline.MEET_YOUR_CODE_HOME = home; // the learning log goes here, never the real one (#9327)
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    for (const width of [375, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(`${await address}?from=${from}&to=${to}`);
      const merge = page.locator(".ov-changes");
      await merge.waitFor();
      // The merge's one question: answered at phone width (coached offline), then read back from the log at laptop width.
      const asked = merge.locator(".ov-merge-question");
      // a was charted before the merge, so the question is about what changed in it (#9492).
      assert.equal(await asked.locator(".ov-merge-q").innerText(), "“This merge changed the code inside main() in a.py. What does a do differently now?”");
      if (width === 375) {
        await asked.locator("textarea").fill("a returns three when run");
        await asked.locator('[data-action="merge-answer"]').click();
        await asked.locator(".ov-check").waitFor();
      }
      await asked.locator(".ov-merge-outcome").waitFor();
      assert.ok((await asked.locator(".ov-merge-outcome").innerText()).startsWith("Answered"));
      assert.equal(await asked.locator("textarea").count(), 0);
      assert.deepEqual(await merge.locator(".ov-changes-commits li").allInnerTexts(), ["feat: Return three from a"]);
      assert.deepEqual(await merge.locator('[data-action="open-changed"]').evaluateAll((els) => els.map((e) => e.dataset.name)), ["a"]);
      assert.deepEqual(await merge.locator(".ov-changes-files li").allInnerTexts(), ["notes.txt"]);
      await page.locator('[data-tab="group:scripts"]').click();
      assert.equal(await page.locator('.ov-changed[data-component="a"]').count(), 1);
      assert.equal(await page.locator('.ov-changed[data-component="b"]').count(), 0);
      assert.equal(await page.locator('[data-component="b"]').count(), 1);
      await page.locator('[data-action="back"]').click();
      await merge.locator('[data-name="a"]').click();
      const lesson = page.locator(".ov-component-lesson");
      await lesson.waitFor();
      await lesson.locator('[data-action="explain"]').click();
      await page.locator(".ov-lesson").waitFor();
      assert.equal(await page.locator("#ov-teach-back").count(), 1);
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.equal(sideways, 0, `no horizontal scroll at ${width}px`);
      // Am I learning? (#9328): the answer above, read back from the log by the header's button.
      await page.locator('[data-action="open-learning"]').click();
      const learning = page.locator(".ov-learning");
      await learning.locator(".ov-learning-total").waitFor();
      assert.equal(await learning.locator(".ov-learning-total").innerText(), "1 lesson in this project: 1 answered, 0 skipped.");
      assert.deepEqual(await learning.locator(".ov-changes-files li").allInnerTexts(), ["b"], "the part never asked about");
      assert.equal(await learning.locator("svg.ov-chart").count(), 2);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);
      await learning.locator('[data-action="close-learning"]').click();
      await lesson.waitFor(); // back where it was opened from
      // The same page without the range is the plain overview.
      await page.goto(await address);
      await page.locator(".ov-grid").first().waitFor();
      assert.equal(await page.locator(".ov-changes, .ov-changed").count(), 0);
      assert.deepEqual(errors, []);
      await page.close();
    }
    const lines = readFileSync(join(home, "learning-log.jsonl"), "utf8").trim().split("\n").map((line) => JSON.parse(line));
    assert.deepEqual(lines.map((l) => [l.outcome, l.from, l.to, l.question_id, l.answer]), [["answered", from, to, "component:python:a", "a returns three when run"]], "one answer, one line");
    assert.equal(typeof lines[0].coaching.missed, "number");
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
    rmSync(home, { recursive: true, force: true });
  }
});

// #9492, replaying PR #105 of this repository: a merge that only dropped an old default plan path from cli.py's main.
// The question asks about that change, not "What is cli for?"; a request typed in the box opens the walk and is not
// logged; a real answer is met with what the part does and at most three plain points.
test("a merge that dropped the old default plan asks about it, and 'teach me' opens the walk", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-pr105-"));
  const home = mkdtempSync(join(tmpdir(), "myc-home-"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", MEET_YOUR_CODE_HOME: home };
  delete env.MEET_YOUR_CODE_MODEL;
  const git = (...args) => execFileSync("git", args, { cwd: dir, env }).toString().trim();
  const commit = (message) => (git("add", "-A"), git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message), git("rev-parse", "HEAD"));
  const cli = (fallback) =>
    'from pathlib import Path\n\nDEFAULT_PLAN = Path("meet-your-code/plan.json")\n' +
    (fallback ? 'OLD_DEFAULT_PLAN = Path("asbuilt/plan.json")\n' : "") +
    "\n\ndef main(plan=DEFAULT_PLAN):\n" +
    (fallback ? "    if plan == DEFAULT_PLAN and not DEFAULT_PLAN.exists() and OLD_DEFAULT_PLAN.exists():\n        plan = OLD_DEFAULT_PLAN\n" : "") +
    '    return plan.read_text()\n\n\nif __name__ == "__main__":\n    main()\n';
  git("init", "-q");
  writeFileSync(join(dir, "cli.py"), cli(true));
  const from = commit("first");
  writeFileSync(join(dir, "cli.py"), cli(false));
  const to = commit("fix: Drop the As-Built name fallbacks");
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env });
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address`)));
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(`${await address}?from=${from}&to=${to}`);
    const asked = page.locator(".ov-merge-question");
    await asked.waitFor();
    const question = "“This merge took two things out of main() in cli.py (DEFAULT_PLAN.exists and OLD_DEFAULT_PLAN). What does cli do differently now, without them?”";
    assert.equal(await asked.locator(".ov-merge-q").innerText(), question);
    // A request is not an answer: it opens the part's walk, and nothing is logged.
    await asked.locator("textarea").fill("teach me how the code works");
    await asked.locator('[data-action="merge-answer"]').click();
    const lesson = page.locator(".ov-component-lesson");
    await lesson.waitFor();
    assert.match(await lesson.locator(".ov-walk-steps li").first().innerText(), /^It starts at main\(\)/);
    assert.equal(readdirSync(home).includes("learning-log.jsonl"), false, "nothing logged as an answer");
    // Back on the first screen the question still waits.
    await page.locator('[data-action="back"]').click();
    await asked.waitFor();
    assert.equal(await asked.locator("textarea").inputValue(), "teach me how the code works", "the words typed are kept");
    await asked.locator("textarea").fill("main reads the plan path it is given");
    await asked.locator('[data-action="merge-answer"]').click();
    const check = asked.locator(".ov-check");
    await check.waitFor();
    const said = await check.innerText();
    assert.match(said, /^cli is .*\. This merge took two things out of main\(\) in cli\.py/, "it opens with the part and the change");
    // The points are the change's facts, never the part's inventory; "plan path" names no PATH.
    assert.deepEqual(await check.locator("li").allInnerTexts(), ["main() no longer uses DEFAULT_PLAN.exists, in cli.py.", "main() no longer uses OLD_DEFAULT_PLAN, in cli.py."]);
    assert.equal(said.split("can't tell").length - 1, 1, "the honesty line, once");
    assert.ok((await check.locator("li").count()) <= 3);
    assert.doesNotMatch(said, /lines? \d+|functions and classes in/, "no bare line numbers, no counts");
    const [line] = readFileSync(join(home, "learning-log.jsonl"), "utf8").trim().split("\n").map((x) => JSON.parse(x));
    assert.deepEqual([line.outcome, `“${line.question}”`], ["answered", question], "the log holds the question shown");
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
    rmSync(home, { recursive: true, force: true });
  }
});

// #9349 in a real browser: a lesson shown is remembered past a server restart, so the next lesson over both changes
// teaches only the part that changed since; the part already taught is marked taught.
test("a second change teaches only the new part, after a server restart", { timeout: 90_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-taught-"));
  const home = mkdtempSync(join(tmpdir(), "myc-home-"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", MEET_YOUR_CODE_HOME: home, MEET_YOUR_CODE_AGENTS: join(home, "agents") }; // launchd stays out (#9351)
  delete env.MEET_YOUR_CODE_MODEL;
  const git = (...args) => execFileSync("git", args, { cwd: dir, env }).toString().trim();
  const commit = (message) => (git("add", "-A"), git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message), git("rev-parse", "HEAD"));
  const source = (name, n) => `def ${name}():\n    return ${n}\n\nif __name__ == "__main__":\n    ${name}()\n`;
  const serve = () => {
    const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env });
    const address = new Promise((resolve, reject) => {
      let out = "";
      run.stdout.on("data", (part) => {
        out += part;
        const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
        if (found) resolve(found[0]);
      });
      run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address`)));
    });
    address.catch(() => {});
    return { run, address };
  };
  // Show the lesson from..to and wait for the page to note what it taught.
  const show = async (page, address, from, to) => {
    const noted = page.waitForResponse((r) => r.url().endsWith("/taught"));
    await page.goto(`${address}?from=${from}&to=${to}`);
    assert.equal((await noted).status(), 200);
    await page.locator(".ov-changes").waitFor();
  };
  const names = (locator) => locator.evaluateAll((els) => els.map((e) => e.dataset.name));
  git("init", "-q");
  writeFileSync(join(dir, "a.py"), source("main", 1));
  writeFileSync(join(dir, "b.py"), source("run", 1));
  const first = commit("first");
  writeFileSync(join(dir, "a.py"), source("main", 2));
  const second = commit("feat: Change a");
  let server = serve();
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await show(page, await server.address, first, second);
    assert.deepEqual(await names(page.locator(".ov-changed[data-action=open-changed]")), ["a"]);
    server.run.kill();

    writeFileSync(join(dir, "b.py"), source("run", 2));
    const third = commit("feat: Change b");
    server = serve(); // drawn from the new commit, as `lessons open` restarts it
    await show(page, await server.address, first, third); // a merge holding both changes
    assert.deepEqual(await names(page.locator(".ov-changed[data-action=open-changed]")), ["b"], "only b is new");
    assert.deepEqual(await names(page.locator(".ov-taught")), ["a"], "a is marked, not taught again");
    assert.equal(await page.locator('.ov-taught[data-name="a"] .ov-taught-badge').innerText(), "taught");
    assert.equal(await page.locator(".ov-merge-q").innerText(), "“This merge changed the code inside run() in b.py. What does b do differently now?”");
    assert.deepEqual(errors, []);
    const lines = readFileSync(join(home, "taught.jsonl"), "utf8").trim().split("\n").map((line) => JSON.parse(line));
    assert.deepEqual(lines.map((l) => [l.from, l.to, l.parts]), [[first, second, ["component:python:a"]], [first, third, ["component:python:b"]]]);
  } finally {
    server.run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
    rmSync(home, { recursive: true, force: true });
  }
});

// #9399 in a real browser: the taxonomy step-4 shape. A signIn callback added to the NextAuth options in lib/auth.ts,
// a file no part owns, is worth a lesson, so the lesson shows the new function at file:line and the parser's reasons.
test("a login change in no part still teaches its function and why", { timeout: 90_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-uncharted-"));
  const home = mkdtempSync(join(tmpdir(), "myc-home-"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", MEET_YOUR_CODE_HOME: home, MEET_YOUR_CODE_AGENTS: join(home, "agents") }; // launchd stays out (#9351)
  delete env.MEET_YOUR_CODE_MODEL;
  const git = (...args) => execFileSync("git", args, { cwd: dir, env }).toString().trim();
  const commit = (message) => (git("add", "-A"), git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message), git("rev-parse", "HEAD"));
  const auth = (callback) => `import { NextAuthOptions } from "next-auth"\n\nexport const authOptions: NextAuthOptions = {\n  callbacks: {\n${callback}    async session({ session }) {\n      return session\n    },\n  },\n}\n`;
  git("init", "-q");
  mkdirSync(join(dir, "lib"));
  mkdirSync(join(dir, "app"));
  writeFileSync(join(dir, "lib/auth.ts"), auth(""));
  writeFileSync(join(dir, "app/page.tsx"), "export default function Page() {\n  return <p>Hi</p>\n}\n");
  const from = commit("first");
  writeFileSync(join(dir, "lib/auth.ts"), auth("    async signIn({ user }) {\n      return !!user.email?.endsWith(process.env.ALLOWED_EMAIL_DOMAIN)\n    },\n"));
  const to = commit("feat: restrict sign-in to our company email domain");
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env });
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address`)));
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(`${await address}?from=${from}&to=${to}`);
    const shown = page.locator(".ov-uncharted");
    await shown.waitFor();
    const text = await shown.innerText();
    assert.match(text, /New function signIn at lib\/auth\.ts:5/);
    // #9400: the plain words show; the parser's exact words wait in a closed fold until asked for.
    assert.match(text, /It now reads the setting ALLOWED_EMAIL_DOMAIN\./);
    assert.doesNotMatch(text, /from the environment: process\.env/);
    await shown.locator("summary", { hasText: "Exact details" }).click();
    assert.match(await shown.innerText(), /lib\/auth\.ts now reads a secret or setting from the environment: process\.env\.ALLOWED_EMAIL_DOMAIN/);
    assert.equal(await page.locator(".ov-empty").innerText(), "It changed no charted part of your program, only the files below.");
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
    rmSync(home, { recursive: true, force: true });
  }
});

// #9352 in a real browser: from where I left off moves on after each lesson seen, and past a server restart comes
// back only for the part that changed; the whole app walks every part; one part opens the lesson picked.
test("Teach me: from where I left off moves on, the whole app walks every part, one part opens its lesson", { timeout: 120_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-teachme-"));
  const home = mkdtempSync(join(tmpdir(), "myc-home-"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", MEET_YOUR_CODE_HOME: home, MEET_YOUR_CODE_AGENTS: join(home, "agents") }; // launchd stays out (#9351)
  delete env.MEET_YOUR_CODE_MODEL;
  const git = (...args) => execFileSync("git", args, { cwd: dir, env }).toString().trim();
  const commit = (message) => (git("add", "-A"), git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message), git("rev-parse", "HEAD"));
  const source = (name, n) => `def ${name}():\n    return ${n}\n\nif __name__ == "__main__":\n    ${name}()\n`;
  const serve = () => {
    const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env });
    const address = new Promise((resolve, reject) => {
      let out = "";
      run.stdout.on("data", (part) => {
        out += part;
        const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
        if (found) resolve(found[0]);
      });
      run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address`)));
    });
    address.catch(() => {});
    return { run, address };
  };
  git("init", "-q");
  writeFileSync(join(dir, "a.py"), source("main", 1));
  writeFileSync(join(dir, "b.py"), source("run", 1));
  writeFileSync(join(dir, "c.py"), source("go", 1));
  const first = commit("first");
  let server = serve();
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const where = page.locator(".ov-tour-where");
    const question = page.locator(".ov-component-lesson .ov-board h2");
    // Click `action` and wait for the lesson it opens to be noted as seen.
    const opensNoted = async (selector) => {
      const noted = page.waitForResponse((r) => r.url().endsWith("/taught") && r.request().method() === "POST");
      await page.locator(selector).click();
      assert.equal((await noted).status(), 200);
    };
    const open = async (address) => {
      await page.goto(address);
      await page.locator(".ov-teach-me").waitFor();
    };
    const leftOff = '[data-action="teach-left-off"]';
    const next = '[data-action="tour-next"]';

    // Nothing seen yet: it starts at the first part, and the first lesson seen moves it on.
    await open(await server.address);
    assert.equal(await page.locator(".ov-teach-me h2").innerText(), "Teach me");
    assert.match(await page.locator(leftOff).innerText(), /Starts at a,/);
    await opensNoted(leftOff);
    assert.equal(await where.innerText(), "From where you left off: part 1 of 3, a");
    assert.equal(await question.innerText(), "“What is a for?”");
    await page.locator('[data-action="tour-stop"]').click();
    await open(await server.address); // a fresh page reads the record afresh
    assert.match(await page.locator(leftOff).innerText(), /Starts at b,/);
    await opensNoted(leftOff);
    assert.equal(await where.innerText(), "From where you left off: part 1 of 2, b");
    await opensNoted(next);
    assert.equal(await where.innerText(), "From where you left off: part 2 of 2, c");
    await page.locator(next).click(); // Done
    assert.match(await page.locator(".ov-teach-me").innerText(), /That was everything new/);
    await page.locator(leftOff).click();
    await page.getByText("Nothing new to teach").first().waitFor();

    // b changes and the server restarts on the new commit: from where I left off comes back for b alone.
    server.run.kill();
    writeFileSync(join(dir, "b.py"), source("run", 2));
    const second = commit("feat: Change b");
    server = serve();
    await open(await server.address);
    await opensNoted(leftOff);
    assert.equal(await where.innerText(), "From where you left off: part 1 of 1, b");
    assert.equal(await question.innerText(), "“What is b for?”");
    await page.locator(next).click();

    // The whole app: every part in order, whatever was seen; then one part picked from the list.
    await page.locator('[data-action="teach-all"]').click();
    for (const [i, name] of ["a", "b", "c"].entries()) {
      assert.equal(await where.innerText(), `The whole app: part ${i + 1} of 3, ${name}`);
      assert.equal(await question.innerText(), `“What is ${name} for?”`);
      await page.locator(next).click();
    }
    assert.match(await page.locator(".ov-teach-me").innerText(), /That was every part of the app/);
    await page.locator('[data-action="teach-pick"]').click();
    await page.locator('[data-action="teach-open"][data-part="component:python:c"]').click();
    assert.equal(await question.innerText(), "“What is c for?”");
    assert.equal(await page.locator(".ov-tour").count(), 0);

    // At phone width the three choices stack inside the screen.
    await page.setViewportSize({ width: 390, height: 844 });
    await open(await server.address);
    assert.ok(await page.locator(".ov-teach-me").evaluate((el) => el.scrollWidth <= el.clientWidth), "no sideways scroll");
    assert.deepEqual(errors, []);
    const lines = readFileSync(join(home, "taught.jsonl"), "utf8").trim().split("\n").map((line) => JSON.parse(line));
    assert.deepEqual(lines.map((l) => [l.from, l.to, l.parts]), [
      [first, first, ["component:python:a"]],
      [first, first, ["component:python:b"]],
      [first, first, ["component:python:c"]],
      [second, second, ["component:python:b"]],
    ]);
  } finally {
    server.run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
    rmSync(home, { recursive: true, force: true });
  }
});

test("markedTitle counts unseen lessons in front of the title and drops the count at 0", () => {
  assert.equal(markedTitle("Meet Your Code — demo", 2), "(2 new) Meet Your Code — demo");
  assert.equal(markedTitle("(2 new) Meet Your Code — demo", 3), "(3 new) Meet Your Code — demo");
  assert.equal(markedTitle("(3 new) Meet Your Code — demo", 0), "Meet Your Code — demo");
});

// Run watchLatest over `answers` (an Error is a refused connection), with `drawn` saying whether each redraw worked.
async function watched(shown, answers, drawn = () => true) {
  const asked = [];
  const seen = [];
  let next;
  watchLatest(
    (range) => (seen.push(`${range.from}..${range.to}`), drawn(seen.length)),
    {
      shown,
      fetchFn: async (path) => {
        asked.push(path);
        const answer = answers.shift();
        if (answer instanceof Error) throw answer;
        return answer.status ? { status: 404, ok: false } : { status: 200, ok: true, json: async () => answer };
      },
      later: (tick) => (next = tick),
    },
  );
  for (let i = 0; i < 8; i += 1) {
    await new Promise((ok) => setImmediate(ok));
    const tick = next;
    next = undefined;
    tick?.();
  }
  return { asked, seen };
}

test("watchLatest redraws only a range other than the one on show, rides out a restarting server and stops at a 404", async () => {
  const { asked, seen } = await watched("a..b", [
    { from: "a", to: "b" }, // the range the tab opened on: not new
    new Error("connection refused"), // the server restarting for the next lesson
    { from: "b", to: "c" },
    { from: "b", to: "c" },
    { status: 404 },
  ]);
  assert.deepEqual(seen, ["b..c"]);
  assert.equal(asked.length, 5, "no ask after the 404");
  assert.ok(asked.every((p) => p === "/latest.json"));
});

test("watchLatest catches up a tab opened on an older range, and tries a failed redraw again", async () => {
  const newer = { from: "b", to: "c" };
  assert.deepEqual((await watched("a..b", [newer, { status: 404 }])).seen, ["b..c"], "the first answer is already newer");
  const { seen } = await watched("a..b", [newer, newer, newer, { status: 404 }], (n) => n > 1);
  assert.deepEqual(seen, ["b..c", "b..c"], "the first redraw failed, the second worked, the third ask is quiet");
});

test("a scheduled review on the range on show is news, and names itself with its quiet changes counted (#9351)", async () => {
  assert.equal(lessonKey({ from: "a", to: "b", review: "daily" }), "a..b daily");
  assert.deepEqual((await watched("a..b", [{ from: "a", to: "b", session: "daily", review: "off" }, { status: 404 }])).seen, ["a..b"]);
  assert.deepEqual((await watched("a..b daily", [{ from: "a", to: "b", session: "daily", review: "off" }, { status: 404 }])).seen, []);
  const html = renderChanges({ ...sampleChanges(), review: "weekly", quiet: [{ what: "3 small <text> edits" }, { what: 4 }] });
  assert.ok(html.includes(`<h2 class="ov-section-head">${REVIEW_TITLES.weekly}</h2>`));
  assert.ok(html.includes("Small changes, no lesson needed: 3 small &lt;text&gt; edits."), "escaped, the bad entry left out");
  assert.ok(html.indexOf("ov-quiet") < html.indexOf("Parts of your program it changed"), "the overview before the lessons");
  assert.ok(renderChanges(sampleChanges()).includes(CHANGES_TITLE), "a merge's lesson keeps its own title");
});

// #9347 in a real browser: a second lesson reaches the open tab by itself, `lessons open` does not open the browser
// again, and while the tab is not looked at its title and favicon say so, until it is looked at.
test("an open lesson tab shows the next lesson in place and marks it until viewed", { timeout: 120_000 }, async () => {
  const dir = mkdtempSync(join(tmpdir(), "myc-follow-"));
  const home = mkdtempSync(join(tmpdir(), "myc-home-"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", MEET_YOUR_CODE_OPEN: "print", MEET_YOUR_CODE_HOME: home, MEET_YOUR_CODE_AGENTS: join(home, "agents") }; // launchd stays out (#9351)
  delete env.MEET_YOUR_CODE_MODEL;
  const git = (...args) => execFileSync("git", args, { cwd: dir, env }).toString().trim();
  const commit = (message) => (git("add", "-A"), git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message), git("rev-parse", "HEAD"));
  const open = (from, to) => execFileSync("uv", ["run", "-q", "meet-your-code", "lessons", "open", dir, from, to], { env, timeout: 90_000 }).toString();
  const source = (n) => `def main():\n    return ${n}\n\nif __name__ == "__main__":\n    main()\n`;
  git("init", "-q");
  // Each lesson here changes a value only, which teaches at the `everything` threshold (#9355).
  writeFileSync(join(dir, ".git", "meet-your-code-lessons.threshold"), "everything\n");
  writeFileSync(join(dir, "a.py"), source(1));
  const first = commit("first");
  writeFileSync(join(dir, "a.py"), source(2));
  const second = commit("feat: Return two");
  let browser;
  try {
    const url = open(first, second).trim();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/\?from=/, "no tab was open, so the browser is asked");
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    // The first draw's merge facts fail (as during a restart): the tab draws its range again at the next ask.
    let failed = 0;
    await page.route("**/changes.json*", (route) => (failed++ ? route.continue() : route.fulfill({ status: 503, body: "{}" })));
    await page.goto(url);
    const commits = page.locator(".ov-changes-commits li");
    await commits.first().waitFor({ timeout: 15_000 });
    assert.equal(failed, 2, "drawn once with the failure, then again");
    assert.deepEqual(await commits.allInnerTexts(), ["feat: Return two"]);
    const title = await page.title();
    // The tester is in another tab.
    const visible = (shown) =>
      page.evaluate((shown) => {
        Object.defineProperty(document, "hidden", { configurable: true, get: () => !shown });
        Object.defineProperty(document, "visibilityState", { configurable: true, get: () => (shown ? "visible" : "hidden") });
        document.dispatchEvent(new Event("visibilitychange"));
      }, shown);
    await visible(false);
    await page.waitForResponse((r) => r.url().endsWith("/latest.json"), { timeout: 10_000 });

    writeFileSync(join(dir, "a.py"), source(3));
    const third = commit("feat: Return three");
    const said = open(second, third);
    assert.doesNotMatch(said, /^http/m, "the open tab updates itself: the browser is not asked");
    assert.match(said, /the open lesson tab shows/);

    await page.locator(".ov-changes-commits li", { hasText: "feat: Return three" }).waitFor({ timeout: 30_000 });
    assert.deepEqual(await commits.allInnerTexts(), ["feat: Return three"]);
    assert.equal(new URL(page.url()).searchParams.get("to"), third);
    await page.waitForFunction((t) => document.title === `(1 new) ${t}`, title, { timeout: 5_000 });
    assert.equal(await page.locator('link[rel="icon"]').getAttribute("href"), DOT_ICON);
    // A click on the redrawn page is handled once: the old page's listener went with it.
    await page.locator('[data-tab="group:scripts"]').click();
    await page.locator('[data-action="back"]').first().waitFor();

    await visible(true);
    assert.equal(await page.title(), title);
    assert.equal(await page.locator('link[rel="icon"]').getAttribute("href"), "data:,");

    // #9351: a scheduled review on the same range is news too; it names itself and counts the quiet changes.
    writeFileSync(join(home, "quiet.jsonl"), JSON.stringify({ repo: realpathSync(dir), to: third, reasons: ["wording only: a.py"] }) + "\n");
    const review = "import sys; from meet_your_code import lessons; sys.exit(lessons.open_lesson(*sys.argv[1:4], review='daily'))";
    execFileSync("uv", ["run", "-q", "python", "-c", review, dir, second, third], { env, timeout: 90_000 });
    await page.locator(".ov-changes h2", { hasText: "Your daily review" }).waitFor({ timeout: 30_000 });
    assert.equal(await page.locator(".ov-quiet").innerText(), "Small changes, no lesson needed: 1 small text edit.");
    assert.equal(new URL(page.url()).searchParams.get("review"), "daily");
    assert.deepEqual(errors, []);

    // Closing the tab tells the server, so the next lesson opens a tab again (in the background).
    // Left just after an ask is answered, so no ask still on its way touches the file after the beacon clears it.
    await page.waitForResponse((r) => r.url().endsWith("/latest.json"), { timeout: 10_000 });
    await page.goto("about:blank"); // leaving the page, as closing the tab does: both fire pagehide
    const polled = join(dir, ".git", "meet-your-code-lessons.polled");
    for (let i = 0; i < 150 && statSync(polled).mtimeMs !== 0; i += 1) await new Promise((ok) => setTimeout(ok, 100));
    assert.equal(statSync(polled).mtimeMs, 0, "the closing tab's beacon reached the server");
    writeFileSync(join(dir, "a.py"), source(4));
    const fourth = commit("feat: Return four");
    assert.match(open(third, fourth), /^http:\/\/127\.0\.0\.1:\d+\/\?from=/, "no tab is open now, so the browser is asked");
  } finally {
    await browser?.close();
    try {
      const pid = Number(readFileSync(join(dir, ".git", "meet-your-code-lessons.server"), "utf8").split(" ")[1]);
      if (pid) process.kill(pid);
    } catch {
      // no server was started, or it already stopped
    }
    rmSync(dir, { recursive: true, force: true });
    rmSync(home, { recursive: true, force: true });
  }
});

// #9356: how insistent lessons are and what their reminder says.
const QUESTION = "What's the code behind the change you just made?";

test("markedTitle asks the reminder's question in the tab when the wording is a question, and drops either mark", () => {
  const plain = "Meet Your Code — demo";
  const asked = markedTitle(plain, 1, QUESTION);
  assert.equal(asked, `(1) ${QUESTION} · ${plain}`);
  assert.equal(markedTitle(asked, 2, QUESTION), `(2) ${QUESTION} · ${plain}`);
  assert.equal(markedTitle(asked, 2), `(2 new) ${plain}`, "the wording changed back");
  assert.equal(markedTitle(markedTitle(plain, 3), 1, QUESTION), asked);
  assert.equal(markedTitle(asked, 0), plain);
});

test("watchLatest hands every answer to onAnswer, a new range or not", async () => {
  const told = [];
  let next;
  const answers = [{ from: "a", to: "b", insistence: "quiet" }, { from: "a", to: "b", insistence: "reminder", reminder: { from: "a", to: "b" } }];
  watchLatest(async () => true, {
    shown: "a..b",
    fetchFn: async () => (answers.length ? { status: 200, ok: true, json: async () => answers.shift() } : { status: 404, ok: false }),
    later: (tick) => (next = tick),
    onAnswer: (said) => told.push(said.insistence),
  });
  for (let i = 0; i < 4; i += 1) {
    await new Promise((ok) => setImmediate(ok));
    const tick = next;
    next = undefined;
    tick?.();
  }
  assert.deepEqual(told, ["quiet", "reminder"]);
});

test("on the plain overview watchLatest takes the newest lesson so far as on show and follows only newer ones", async () => {
  const { seen } = await watched(null, [{ from: "a", to: "b" }, { from: "a", to: "b" }, { from: "b", to: "c" }, { status: 404 }]);
  assert.deepEqual(seen, ["b..c"]);
  const fresh = await watched(null, [{ from: null, to: null }, { from: "a", to: "b" }, { status: 404 }]);
  assert.deepEqual(fresh.seen, ["a..b"], "a folder with no lesson yet follows its first");
});

test("the reminder shows its words with Show me and Later only while one waits", () => {
  assert.equal(renderReminder({ words: QUESTION, reminder: null }), "");
  assert.equal(renderReminder(undefined), "");
  const html = renderReminder({ words: "<b>new</b>", reminder: { from: "a", to: "b" } });
  assert.ok(html.includes("&lt;b&gt;new&lt;/b&gt;"));
  assert.ok(html.includes('data-action="reminder-seen">Show me<'));
  assert.ok(html.includes('data-action="reminder-later">Later<'));
});

function sampleSettings(over = {}) {
  return {
    on: true, preset: "finished-features", trigger: "merge", threshold: "behaviour", insistence: "background", wording: "new", review: "off", reminder: null,
    choices: {
      presets: {
        "as-it-happens": { name: "As it happens", about: "After each commit." },
        "finished-features": { name: "Finished features", about: "After each merge." },
        "study-session": { name: "Study session", about: "No tab opens." },
      },
      insistence: { quiet: "Only mark the tab", background: "Open a tab in the background", reminder: "Keep a reminder until I look" },
      wordings: { new: "Something new you haven't seen", question: QUESTION },
    },
    ...over,
  };
}

test("the settings panel shows the presets, marks the one in force, and says when lessons are off or mixed", () => {
  const on = renderSettings(sampleSettings());
  assert.ok(on.includes(SETTINGS_TITLE));
  assert.ok(on.includes("Now: Finished features."));
  assert.ok(on.includes('data-value="finished-features" aria-pressed="true"'));
  assert.ok(on.includes('data-value="study-session" aria-pressed="false"'));
  assert.ok(on.includes('data-action="set-insistence" data-value="background" aria-pressed="true"'));
  assert.ok(on.includes('data-action="set-wording" data-value="new" aria-pressed="true"'));
  assert.ok(on.includes("Keep a reminder until I look") && on.includes("What&#39;s the code behind"));
  assert.ok(on.includes('data-action="set-off" data-value="off" aria-pressed="false"'));
  const off = renderSettings(sampleSettings({ on: false, preset: null }));
  assert.ok(off.includes("Lessons are off in this folder: no lesson opens and no review comes. To turn them back on, pick one of the others below."));
  assert.equal(off.match(/aria-pressed="true"/g).length, 1, "only Off is in force while off");
  assert.ok(off.includes('data-action="set-off" data-value="off" aria-pressed="true"'));
  const study = renderSettings(sampleSettings({ preset: "study-session", insistence: "quiet", review: "daily", daily: "18:00" }));
  assert.ok(study.includes("Now: Study session. No tab opens when you merge; your one review a day comes at 18:00."));
  assert.ok(renderSettings(sampleSettings({ preset: null, insistence: "reminder" })).includes("Now: your own mix."));
  assert.ok(renderSettings(sampleSettings(), { pending: true }).includes(" disabled"));
  assert.ok(renderSettings(sampleSettings(), { error: "post-commit <exists>" }).includes("post-commit &lt;exists&gt;"));
  assert.ok(renderSettings({ error: "boom" }).includes("Could not read the lesson settings: boom"));
  assert.ok(renderSettings(sampleSettings({ problem: "post-merge is not executable" })).includes("Lessons are set, but git will not run them: post-merge is not executable"));
  assert.equal(renderSettings(undefined), "");
});

test("mountSettings shows nothing without settings, sends a choice, redraws with the answer and says a refusal", async () => {
  const { root: none } = fakeRoot();
  await mountSettings(none, async () => ({ status: 404, ok: false, json: async () => ({}) }));
  assert.equal(none.innerHTML, "");

  const { root, click } = fakeRoot();
  const sent = [];
  const replies = [sampleSettings({ preset: "study-session", insistence: "quiet", review: "daily" }), { error: "refused: post-commit" }];
  await mountSettings(root, async () => ({ status: 200, ok: true, json: async () => sampleSettings() }), async (body) => (sent.push(body), replies.shift()));
  assert.ok(root.innerHTML.includes("Now: Finished features."));
  await click({ "data-action": "set-preset", "data-value": "study-session" });
  assert.deepEqual(sent, [{ preset: "study-session" }]);
  assert.ok(root.innerHTML.includes("Now: Study session."));
  await click({ "data-action": "set-wording", "data-value": "question" });
  assert.deepEqual(sent[1], { wording: "question" });
  assert.ok(root.innerHTML.includes("refused: post-commit"));
  assert.ok(root.innerHTML.includes("Now: Study session."), "a refusal keeps what was in force");
  replies.push(sampleSettings({ on: false, preset: null, said: "lessons off." }));
  await click({ "data-action": "set-off", "data-value": "off" });
  assert.deepEqual(sent[2], { off: true }, "Off asks the server to do what `lessons off` does");
  assert.ok(root.innerHTML.includes("Lessons are off in this folder: no lesson opens"));
  assert.equal(root.innerHTML.includes("refused: post-commit"), false, "a choice that worked clears the old refusal");

  // Off done but for a post-merge hook someone else wrote: the panel shows lessons off and names the hook left.
  const { root: left, click: clickLeft } = fakeRoot();
  const refused = { ...sampleSettings({ on: false, preset: null }), error: ".git/hooks/post-merge was not written by Meet Your Code, so it was left alone." };
  await mountSettings(left, async () => ({ status: 200, ok: true, json: async () => sampleSettings({ preset: "as-it-happens" }) }), async () => refused);
  await clickLeft({ "data-action": "set-off", "data-value": "off" });
  assert.ok(left.innerHTML.includes("Lessons are off in this folder: no lesson opens"));
  assert.ok(left.innerHTML.includes("post-merge was not written by Meet Your Code, so it was left alone."));
  assert.equal(left.innerHTML.includes("Now: As it happens."), false);
  assert.ok(renderSettings(sampleSettings({ schedule_problem: "schedule <broken>" })).includes("schedule &lt;broken&gt;"));
});

test("How lessons reach you is linked beside Am I learning? and from its view, down to the panel; /try/ has neither", () => {
  const data = samplePythonData();
  const link = `href="#lesson-settings">${SETTINGS_TITLE}</a>`;
  assert.equal(renderOverview(data).includes(link), false, "no log and no settings (/try/)");
  const header = renderHeader(data, true);
  assert.ok(header.indexOf('data-action="open-learning"') < header.indexOf(link), "beside Am I learning?, after it");
  assert.ok(renderLearning(sampleLearning()).includes(link));
  assert.ok(renderLearning({ error: "no log" }).includes(link), "there even when the log could not be read");
});

// #9356 in a real browser: a preset picked on the page changes what the next lesson does. Study session, picked on the
// plain overview: that tab is only marked and, closed, no tab opens. Then a reminder with the question: it stays when
// the tab is looked at and after a reload, until Show me, which opens its lesson from a detail view.
test("a preset chosen on the page changes how the next lesson reaches you", { timeout: 180_000 }, async () => {
  const dir = mkdtempSync(join(tmpdir(), "myc-insist-"));
  const home = mkdtempSync(join(tmpdir(), "myc-home-"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", MEET_YOUR_CODE_OPEN: "print", MEET_YOUR_CODE_HOME: home, MEET_YOUR_CODE_AGENTS: join(home, "agents") }; // launchd stays out (#9351)
  delete env.MEET_YOUR_CODE_MODEL;
  const git = (...args) => execFileSync("git", args, { cwd: dir, env }).toString().trim();
  const open = (from, to) => execFileSync("uv", ["run", "-q", "meet-your-code", "lessons", "open", dir, from, to], { env, timeout: 90_000 }).toString();
  // Each commit adds a function, which teaches at every preset's threshold (behaviour).
  const source = (n) =>
    `${Array.from({ length: n }, (_, i) => `def step${i + 1}():\n    return ${i + 1}\n\n`).join("")}def main():\n    return ${Array.from({ length: n }, (_, i) => `step${i + 1}()`).join(" + ")}\n\nif __name__ == "__main__":\n    main()\n`;
  const shas = [];
  const commit = (n) => {
    writeFileSync(join(dir, "a.py"), source(n));
    git("add", "-A");
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", `feat: Step ${n}`);
    shas[n] = git("rev-parse", "HEAD");
    return shas[n];
  };
  git("init", "-q");
  commit(1);
  commit(2);
  let browser;
  try {
    const url = open(shas[1], shas[2]).trim();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/\?from=/);
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(new URL("/", url).href); // the plain overview, first use
    await page.locator('[data-tab="group:scripts"]').waitFor({ timeout: 15_000 });
    const settings = page.locator(".ov-settings");
    await settings.getByText("Lessons are off in this folder:").waitFor({ timeout: 10_000 });
    const title = await page.title();
    const visible = (shown) =>
      page.evaluate((shown) => {
        Object.defineProperty(document, "hidden", { configurable: true, get: () => !shown });
        Object.defineProperty(document, "visibilityState", { configurable: true, get: () => (shown ? "visible" : "hidden") });
        document.dispatchEvent(new Event("visibilitychange"));
      }, shown);

    // Study session: quiet marks only.
    await page.locator('[data-action="set-preset"][data-value="study-session"]').click();
    await settings.getByText("Now: Study session.").waitFor({ timeout: 10_000 });
    assert.equal(await page.locator('[data-value="study-session"]').getAttribute("aria-pressed"), "true");
    await visible(false);
    await page.waitForResponse((r) => r.url().endsWith("/latest.json"), { timeout: 10_000 });
    assert.match(open(shas[2], commit(3)), /the open lesson tab shows/);
    await page.waitForFunction((t) => document.title === `(1 new) ${t}`, title, { timeout: 30_000 });
    await page.locator(".ov-changes-commits li", { hasText: "feat: Step 3" }).waitFor({ timeout: 5_000 });
    assert.equal(await page.locator(".ov-reminder").count(), 0, "no reminder at quiet");
    await page.goto("about:blank"); // the tab closes
    const polled = join(dir, ".git", "meet-your-code-lessons.polled");
    for (let i = 0; i < 50 && statSync(polled).mtimeMs !== 0; i += 1) await new Promise((ok) => setTimeout(ok, 100));
    const said = open(shas[3], commit(4));
    assert.doesNotMatch(said, /^http/m, "quiet never opens a tab");
    assert.match(said, /lessons are quiet here, so no tab opens/);

    // Fine-tuned to a reminder worded as a question.
    await page.goto(url);
    await page.locator(".ov-changes-commits li", { hasText: "feat: Step 4" }).waitFor({ timeout: 30_000 });
    await page.locator(".ov-settings-fine summary").click();
    await page.locator('[data-action="set-insistence"][data-value="reminder"]').click();
    await settings.getByText("Now: your own mix.").waitFor({ timeout: 10_000 });
    await page.locator('[data-action="set-wording"][data-value="question"]').click();
    await page.locator('[data-action="set-wording"][data-value="question"][aria-pressed="true"]').waitFor({ timeout: 10_000 });
    assert.equal(await page.locator(".ov-settings-fine").getAttribute("open"), "", "Fine-tune stays open after a choice");
    await visible(false);
    await page.waitForResponse((r) => r.url().endsWith("/latest.json"), { timeout: 10_000 });
    assert.match(open(shas[4], commit(5)), /the open lesson tab shows/);
    const reminder = page.locator(".ov-reminder");
    await reminder.getByText(QUESTION).waitFor({ timeout: 30_000 });
    await page.waitForFunction((t) => document.title === `(1) What's the code behind the change you just made? · ${t}`, title, { timeout: 5_000 });
    await visible(true);
    assert.equal(await reminder.count(), 1, "looking at the tab does not end the reminder");
    assert.match(await page.title(), /^\(1\) What's the code/);
    await page.reload();
    await reminder.getByText(QUESTION).waitFor({ timeout: 15_000 });
    await page.locator('[data-tab="group:scripts"]').click(); // away from the lesson, into a detail view
    await page.locator('[data-action="back"]').first().waitFor();
    assert.equal(await page.locator(".ov-changes").count(), 0);
    await reminder.getByRole("button", { name: "Show me" }).dblclick(); // two clicks overlap: one redraw, one end
    await page.waitForFunction(() => !document.querySelector(".ov-reminder"), null, { timeout: 10_000 });
    await page.locator(".ov-changes-commits li", { hasText: "feat: Step 5" }).waitFor({ timeout: 5_000 });
    assert.equal(await page.title(), title);
    assert.throws(() => statSync(join(dir, ".git", "meet-your-code-lessons.reminder")), "the reminder ended on the server too");

    // #9398: Am I learning? and the link beside it both lead down to the panel, where Off does what `lessons off` does.
    await page.locator('[data-action="open-learning"]').click();
    await page.locator(".ov-learning .ov-settings-link").waitFor({ timeout: 10_000 });
    await page.locator('[data-action="close-learning"]').click();
    await page.evaluate(() => window.scrollTo(0, 0));
    const link = page.locator("header .ov-settings-link");
    const before = await page.locator('[data-action="open-learning"]').boundingBox();
    await link.click();
    await page.waitForFunction(() => document.getElementById("lesson-settings").getBoundingClientRect().top < innerHeight, null, { timeout: 5_000 });
    assert.deepEqual(await page.locator('[data-action="open-learning"]').boundingBox().then((b) => b.x), before.x, "the header did not move");
    assert.equal(readdirSync(join(home, "agents")).length, 1, "Study session left its daily review's agent");
    await page.locator('[data-action="set-off"]').click();
    await settings.getByText("Lessons are off in this folder: no lesson opens and no review comes.").waitFor({ timeout: 10_000 });
    assert.equal(await page.locator('[data-action="set-off"]').getAttribute("aria-pressed"), "true");
    assert.throws(() => statSync(join(dir, ".git", "hooks", "post-merge")), "the hook is gone");
    assert.deepEqual(readdirSync(join(home, "agents")), [], "and the review's agent");
    assert.deepEqual(errors, []);
  } finally {
    await browser?.close();
    try {
      const pid = Number(readFileSync(join(dir, ".git", "meet-your-code-lessons.server"), "utf8").split(" ")[1]);
      if (pid) process.kill(pid);
    } catch {
      // no server was started, or it already stopped
    }
    rmSync(dir, { recursive: true, force: true });
    rmSync(home, { recursive: true, force: true });
  }
});
