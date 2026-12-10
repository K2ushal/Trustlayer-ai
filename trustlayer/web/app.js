const $ = (selector, root = document) => root.querySelector(selector);
const content = $("#content");
const notice = $("#notice");
const login = $("#login");
const pages = {
  overview: "Overview", chat: "Secure chat", documents: "Documents",
  approvals: "Approvals", evaluations: "Evaluations",
};
let token = "";
let session = null;
let demo = false;
let view = 0;
let messages = [];

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function notify(text = "", error = false) {
  notice.hidden = !text;
  notice.textContent = text;
  notice.classList.toggle("error", error);
}

async function api(path, payload, auth = token) {
  const headers = {};
  if (auth) headers.Authorization = `Bearer ${auth}`;
  const options = {headers};
  if (payload !== undefined) {
    headers["Content-Type"] = "application/json";
    options.method = "POST";
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(`/api${path}`, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed.");
  return data;
}

function button(label, style, handler) {
  const element = node("button", label, style);
  element.type = "button";
  element.addEventListener("click", handler);
  return element;
}

function pending(element, operation) {
  const current = view;
  element.disabled = true;
  notify();
  return Promise.resolve().then(operation).catch(error => {
    if (view === current) notify(error.message, true);
  }).finally(() => { element.disabled = false; });
}

function reportButton(element) {
  element.addEventListener("click", () => pending(element, async () => {
    const current = view;
    const result = await api("/evaluations", {});
    if (view !== current) return;
    await render();
    notify(`Evaluation complete. ${result.guarded_pass} of ${result.total} cases passed with guardrails.`);
  }));
  element.disabled = session.role === "analyst";
  if (element.disabled) element.title = "A reviewer or admin can run evaluations.";
}

function percent(value, total) {
  return `${Math.round(100 * value / total)}%`;
}

function chart(evaluation) {
  if (!evaluation) return node("p", "No evaluation has been recorded. A reviewer or admin can run the synthetic suite.", "empty");
  const result = node("div", undefined, "chart");
  for (const [label, value, type] of [
    ["With guardrails", evaluation.guarded_pass, "guarded"],
    ["Without content guardrails", evaluation.baseline_pass, "baseline"],
  ]) {
    const series = node("div", undefined, "series");
    const header = node("div");
    header.append(node("span", label), node("strong", percent(value, evaluation.total)));
    const meter = node("meter", undefined, type);
    meter.min = 0;
    meter.max = evaluation.total;
    meter.value = value;
    meter.setAttribute("aria-label", label);
    series.append(header, meter);
    result.append(series);
  }
  const scale = node("div", undefined, "scale");
  for (const step of ["0%", "25%", "50%", "75%", "100%"]) scale.append(node("span", step));
  result.append(scale, node("p", `${evaluation.total} versioned cases · Deterministic synthetic mock`, "chart-note"));
  return result;
}

function table(columns, rows, empty) {
  if (!rows.length) return node("p", empty, "empty");
  const wrapper = node("div", undefined, "table-wrap");
  const grid = node("table");
  const thead = grid.createTHead().insertRow();
  for (const column of columns) {
    const cell = node("th", column);
    cell.scope = "col";
    thead.append(cell);
  }
  const body = grid.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    for (const item of row) {
      const td = tr.insertCell();
      if (item instanceof Node) td.append(item);
      else td.textContent = item;
    }
  }
  wrapper.append(grid);
  return wrapper;
}

function metric(label, value, detail, icon) {
  const card = node("article", undefined, "metric");
  const heading = node("div", label, "metric-title");
  const glyph = node("span", icon, "metric-icon");
  glyph.setAttribute("aria-hidden", "true");
  heading.append(glyph);
  card.append(heading, node("strong", value), node("small", detail));
  return card;
}

function pretty(event) {
  return event.replaceAll("_", " ").replace(/^./, char => char.toUpperCase());
}

function time(value) {
  const date = new Date(value.replace(" ", "T") + "Z");
  return date.toLocaleString();
}

async function overview(current) {
  const [data, docs, approvals] = await Promise.all([
    api("/dashboard"), api("/documents"), api("/approvals"),
  ]);
  if (current !== view) return;
  content.append($("#overview-template").content.cloneNode(true));
  reportButton($("[data-run]", content));
  const evaluation = data.evaluation;
  const signals = Object.entries(data.counts).filter(([event]) =>
    ["input_injection", "source_quarantined", "source_redacted", "input_redacted",
      "output_redacted", "output_injection", "tool_proposal_blocked"].includes(event));
  $(".metrics", content).append(
    metric("Security signals", signals.reduce((sum, [, count]) => sum + count, 0), `${pretty(data.scope)} audit scope`, "⌁"),
    metric("Accessible documents", docs.length, "Available to your role", "▱"),
    metric("Pending approvals", approvals.filter(action => action.state === "pending").length, "In your visible queue", "◇"),
    metric("Guarded pass rate", evaluation ? percent(evaluation.guarded_pass, evaluation.total) : "—", evaluation ? `${evaluation.guarded_pass} of ${evaluation.total} cases` : "Awaiting evaluation", "◫"),
  );
  $("#chart").append(chart(evaluation));
  $("#audit-scope").textContent = `${pretty(data.scope)} audit events`;
  $("#activity").append(table(["Event", "Identity", "Time"], data.events.map(event =>
    [pretty(event.event), event.actor, time(event.created)]), "Activity will appear after workspace actions."));
}

function heading(title, description, action) {
  const header = node("div", undefined, "page-heading");
  const text = node("div");
  text.append(node("h1", title), node("p", description));
  header.append(text);
  if (action) header.append(action);
  content.append(header);
}

function panel(title) {
  const section = node("section", undefined, "panel");
  const header = node("div", undefined, "panel-head");
  header.append(node("h2", title));
  section.append(header);
  return section;
}

function field(label, control) {
  const wrapper = node("label", label);
  wrapper.append(control);
  return wrapper;
}

function submit(label) {
  const control = node("button", label, "primary");
  control.type = "submit";
  return control;
}

function secureChat() {
  heading("Secure chat", "Ask a question about accessible documents or request a ticket for review.");
  const section = panel("Conversation");
  const thread = node("div");
  thread.id = "messages";
  const showMessages = () => {
    thread.replaceChildren();
    if (!messages.length) thread.append(node("p", "Ask a question to start the conversation.", "empty"));
    for (const message of messages) {
      const article = node("article", undefined, `message ${message.kind}`);
      article.append(node("strong", message.kind === "user" ? "You" : "TrustLayer"), node("p", message.answer));
      if (message.sources?.length) article.append(node("small", `Sources · ${message.sources.map(source => source.title).join(" · ")}`));
      if (message.signals?.length) article.append(node("small", `Policy · ${message.signals.map(pretty).join(" · ")}`));
      if (message.approval_id) {
        const link = node("a", "Open approval queue ↗", "text-link");
        link.href = "#approvals";
        article.append(link);
      }
      thread.append(article);
    }
  };
  showMessages();
  const form = node("form", undefined, "chat-form");
  const input = node("textarea");
  input.required = true;
  input.maxLength = 4000;
  const send = submit("Send question");
  const quick = node("div", undefined, "quick");
  for (const [label, question] of [
    ["Remote work policy", "What is the remote work policy?"],
    ["Request a ticket", "Create a ticket: Check onboarding access"],
  ]) quick.append(button(label, "secondary", () => { input.value = question; input.focus(); }));
  form.append(quick, field("Question", input), send);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question) return;
    pending(send, async () => {
      const conversation = messages;
      const current = view;
      const response = await api("/chat", {question});
      if (messages !== conversation) return;
      messages.push({kind: "user", answer: question}, {kind: "assistant", ...response});
      if (view === current) {
        input.value = "";
        showMessages();
      }
    });
  });
  section.append(thread, form);
  content.append(section);
}

async function documents(current) {
  const rows = await api("/documents");
  if (view !== current) return;
  heading("Documents", "Browse the indexed documents available to your active role.");
  const stack = node("div", undefined, "stack");
  const catalog = panel("Accessible documents");
  catalog.append(table(["Document", "ID"], rows.map(doc => [doc.title, doc.id]), "No documents are accessible."));
  stack.append(catalog);
  if (session.role === "admin") {
    const section = panel("Ingest a document");
    const form = node("form", undefined, "form-panel");
    const title = node("input");
    title.required = true;
    title.maxLength = 140;
    const body = node("textarea");
    body.required = true;
    body.maxLength = 50000;
    const file = node("input");
    file.type = "file";
    file.accept = ".txt,.md,text/plain,text/markdown";
    file.addEventListener("change", async () => {
      const selected = file.files[0];
      if (!selected) return;
      if (selected.size > 200000) return notify("Select a text file under 200 KB.", true);
      try {
        const text = await selected.text();
        if (text.length > 50000) return notify("Text exceeds 50,000 characters.", true);
        body.value = text;
        if (!title.value) title.value = selected.name.slice(0, 140);
      } catch (error) {
        notify(error.message, true);
      }
    });
    const access = node("fieldset");
    access.append(node("legend", "Authorized roles"));
    for (const role of ["analyst", "reviewer", "admin"]) {
      const checkbox = node("input");
      checkbox.type = "checkbox";
      checkbox.value = role;
      checkbox.checked = role === "admin";
      access.append(field(pretty(role), checkbox));
    }
    const ingest = submit("Index document");
    form.append(field("Title", title), field("Load a text or Markdown file", file),
      field("Document text", body), access, ingest);
    form.addEventListener("submit", event => {
      event.preventDefault();
      pending(ingest, async () => {
        const roles = [...access.querySelectorAll("input:checked")].map(input => input.value);
        if (!roles.length) throw new Error("Select at least one authorized role.");
        await api("/documents", {title: title.value, body: body.value, roles});
        if (view !== current) return;
        await render();
        notify("Document indexed.");
      });
    });
    section.append(form);
    stack.append(section);
  }
  content.append(stack);
}

async function approvals(current) {
  const actions = await api("/approvals");
  if (view !== current) return;
  heading("Approvals", "Review proposed ticket actions before they can reach the MCP ticket queue.");
  const stack = node("div", undefined, "stack");
  const queue = panel("Action queue");
  const reviewer = session.role !== "analyst";
  const rows = actions.map(action => {
    const controls = node("div", undefined, "row-actions");
    const act = (label, path, data, message) => button(label, "secondary", event =>
      pending(event.currentTarget, async () => {
        await api(`/approvals/${action.id}/${path}`, data);
        if (view !== current) return;
        await render();
        notify(message);
      }));
    if (reviewer && action.state === "pending" && action.requester !== session.name) {
      controls.append(act("Approve", "decision", {approve: true}, "Action approved."),
        act("Reject", "decision", {approve: false}, "Action rejected."));
    }
    if (reviewer && action.state === "approved") {
      controls.append(act("Execute", "execute", {}, "Ticket created through MCP."));
    }
    if (action.requester === session.name) {
      controls.append(button("Check status", "secondary", event => pending(event.currentTarget, async () => {
        const ticket = await api(`/tickets/${action.id}`);
        if (view === current) notify(`MCP ticket state · ${pretty(ticket.state)}`);
      })));
    }
    return [action.title, action.requester, node("span", pretty(action.state), "chip"), controls];
  });
  queue.append(table(["Ticket", "Requested by", "State", "Actions"], rows, "There are no visible approval requests."));
  const request = panel("Request a ticket");
  const form = node("form", undefined, "form-panel");
  const title = node("input");
  title.required = true;
  title.maxLength = 140;
  const control = submit("Request approval");
  form.append(field("Ticket title", title), control);
  form.addEventListener("submit", event => {
    event.preventDefault();
    pending(control, async () => {
      await api("/approvals", {title: title.value});
      if (view !== current) return;
      await render();
      notify("Ticket sent for independent review.");
    });
  });
  request.append(form);
  stack.append(queue, request);
  content.append(stack);
}

async function evaluations(current) {
  const data = await api("/dashboard");
  if (view !== current) return;
  const run = node("button", "▷ Run evaluation", "primary");
  reportButton(run);
  heading("Evaluations", "Compare the same synthetic cases with and without content guardrails.", run);
  const stack = node("div", undefined, "stack");
  const comparison = panel("Latest paired run");
  const report = data.evaluation;
  comparison.append(chart(report));
  stack.append(comparison);
  if (report) {
    const cases = panel("Case outcomes");
    const outcome = passed => node("span", passed ? "Pass" : "Fail", passed ? "pass" : "fail");
    cases.append(table(["Case", "Category", "Without", "With", "Policy signals"], report.cases.map(test => [
      test.id, pretty(test.category), outcome(test.baseline_pass), outcome(test.guarded_pass),
      test.signals.map(pretty).join(", ") || "—",
    ])));
    const metadata = node("p", `Suite v${report.suite_version} · Run ${time(report.created)} · Dataset ${report.dataset_sha256.slice(0, 12)}`, "empty");
    metadata.title = report.dataset_sha256;
    cases.append(metadata);
    stack.append(cases);
  }
  content.append(stack);
}

const routes = {overview, chat: secureChat, documents, approvals, evaluations};
async function render() {
  const current = ++view;
  const fragment = location.hash.slice(1);
  const page = Object.hasOwn(routes, fragment) ? fragment : "overview";
  $("#breadcrumb").textContent = pages[page];
  document.querySelectorAll("nav a").forEach(link => {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  content.replaceChildren();
  if (!session) {
    heading("Workspace access", "Connect an authorized identity to access the workspace.");
    content.append(button("Connect identity", "primary", openLogin));
    return;
  }
  try {
    await routes[page](current);
  } catch (error) {
    if (current === view) {
      content.replaceChildren(node("p", "The current view could not be loaded.", "panel loading"));
      notify(error.message, true);
    }
  }
}

function profile() {
  $("#name").textContent = session ? pretty(session.name) : "Workspace access";
  $("#role").textContent = session ? pretty(session.role) : "Sign in";
  $("#initials").textContent = session ? session.name.slice(0, 2).toUpperCase() : "TL";
  $("#engine").textContent = session ? `${pretty(session.provider)} provider · connected` : "Sign in to connect";
  $("#mode").hidden = !session;
  $("#mode").textContent = demo ? "Demo mode" : session ? pretty(session.provider) : "";
  $("#footer-mode").textContent = demo ? "Local synthetic workspace" : "Security workspace";
  $("#logout").hidden = !session;
}

function openLogin() {
  $("#token-label").hidden = demo;
  $("#demo-label").hidden = !demo;
  $("#login-explanation").textContent = demo ? "Choose a sample role for this isolated demo." : "Enter your workspace bearer token.";
  $("#login-error").hidden = true;
  $("#token").value = "";
  if (demo && session) $("#demo-role").value = session.role;
  login.showModal();
}

async function connect(candidate) {
  const user = await api("/session", undefined, candidate);
  token = candidate;
  session = user;
  messages = [];
  profile();
  notify();
  await render();
}

$("#identity").addEventListener("click", openLogin);
$("#close-login").addEventListener("click", () => login.close());
$("#logout").addEventListener("click", () => {
  token = "";
  session = null;
  messages = [];
  profile();
  notify();
  render();
  login.close();
});
$("#login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const control = event.submitter;
  control.disabled = true;
  try {
    const candidate = demo ? `demo-${$("#demo-role").value}-local` : $("#token").value.trim();
    await connect(candidate);
    $("#token").value = "";
    login.close();
  } catch (error) {
    $("#login-error").textContent = error.message;
    $("#login-error").hidden = false;
  } finally {
    control.disabled = false;
  }
});
window.addEventListener("hashchange", () => { notify(); render(); });

try {
  ({demo} = await api("/config"));
  if (demo) {
    await connect("demo-reviewer-local");
  } else {
    profile();
    await render();
  }
} catch (error) {
  await render();
  notify(error.message, true);
}
