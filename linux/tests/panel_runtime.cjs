/* Runtime checks for app.js. Browser layout is verified separately. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function panel() {
  const elements = new Map();
  const markup = fs.readFileSync(path.join(__dirname, "../web/index.html"), "utf8");
  for (const [, id] of markup.matchAll(/\bid="([^"]+)"/g)) {
    elements.set(id, {
      id, value: "", textContent: "", className: "", hidden: false,
      disabled: false, checked: false, scrollTop: 0, clientHeight: 300, scrollHeight: 300,
      attributes: {}, listeners: {},
      setAttribute(name, value) { this.attributes[name] = String(value); },
      getAttribute(name) { return this.attributes[name]; },
      addEventListener(name, handler) { this.listeners[name] = handler; },
      focus() { document.activeElement = this; },
    });
  }
  const document = {getElementById: id => elements.get(id), activeElement: null};
  const context = vm.createContext({
    document, window: {location: {hash: "", pathname: "/", search: ""}, addEventListener() {}},
    history: {replaceState() {}}, sessionStorage: {getItem() {return "";}, setItem() {}, removeItem() {}},
    setTimeout() {return 1;}, clearTimeout() {}, URLSearchParams, AbortController,
    confirm() {return true;}, fetch: async () => {throw new Error("Unexpected request");},
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "../web/app.js"), "utf8"), context);
  return {context, element: id => elements.get(id), run: code => vm.runInContext(code, context)};
}

function state() {
  return {
    system_time: "2026-12-02 12:00:00 +0800", started_at: "2026-12-02 11:00:00 +0800",
    launched_by: "manual", run_state: "stopped", keepalive_enabled: false,
    next_check: null, remaining_seconds: null,
    settings: {username: "student", has_password: true, interval_minutes: 15, mode: "auto"},
    config_error: "", autostart: {installed: true, enabled: false, linger: false, boot_enabled: false, error: ""},
    teaching_client: {available: true}, result: null, logs: [],
  };
}

async function main() {
  {
    const p = panel(), snapshot = state();
    snapshot.settings.has_password = false;
    p.context.snapshot = snapshot;
    p.run("render(snapshot)");
    assert.equal(p.element("tab-settings").getAttribute("aria-selected"), "true", "missing credentials must open settings");
    assert.equal(p.element("panel-overview").hidden, true);
    p.element("tab-logs").listeners.click();
    p.run("render(snapshot)");
    assert.equal(p.element("tab-logs").getAttribute("aria-selected"), "true", "poll must preserve user's selected tab");
    assert.equal(p.element("panel-settings").hidden, true);
  }
  {
    const p = panel();
    p.context.snapshot = state();
    p.run("render(snapshot)");
    assert.equal(p.element("tab-overview").getAttribute("aria-selected"), "true");
    const key = name => ({key: name, preventDefault() {}});
    p.element("tab-overview").listeners.keydown(key("ArrowRight"));
    assert.equal(p.context.document.activeElement.id, "tab-settings");
    assert.equal(p.element("panel-settings").hidden, false);
    p.element("tab-settings").listeners.keydown(key("End"));
    assert.equal(p.context.document.activeElement.id, "tab-logs");
    p.element("tab-logs").listeners.keydown(key("Home"));
    assert.equal(p.context.document.activeElement.id, "tab-overview");
    p.element("tab-overview").listeners.keydown(key("ArrowLeft"));
    assert.equal(p.context.document.activeElement.id, "tab-logs");
  }
  {
    const p = panel(), snapshot = state();
    snapshot.result = {online: true, state: "online", message: "已认证", portal: "teaching", account: "student", ip: "192.0.2.8", checked_at: "12:00", internet_state: "offline", internet_message: "测试连接失败", internet_checked_at: "12:01", details: {sum_bytes: 0, sum_seconds: 90}};
    p.context.snapshot = snapshot;
    p.run("render(snapshot)");
    assert.equal(p.element("login-status").textContent, "已认证");
    assert.equal(p.element("internet-status").textContent, "检查未通过", "authentication must not imply internet availability");
    assert.equal(p.element("detail-flow").textContent, "0 B", "zero flow is a real value");
    assert.equal(p.element("detail-duration").textContent, "1 分 30 秒");
    assert.match(p.element("internet-checked").textContent, /12:01/);
    delete snapshot.result.internet_state;
    p.run("render(snapshot)");
    assert.equal(p.element("internet-status").textContent, "尚未确认");
  }
  {
    const p = panel();
    p.context.snapshot = state();
    p.run("render(snapshot)");
    p.context.pendingRequests = [];
    let settle;
    p.context.fetch = async (url, options) => {
      p.context.pendingRequests.push({url, options});
      return new Promise(resolve => {settle = () => resolve({ok: false, status: 500, json: async () => ({error: "操作失败"})});});
    };
    const first = p.element("check").listeners.click();
    p.element("check").listeners.click();
    assert.equal(p.context.pendingRequests.length, 1, "pending command must not be submitted twice");
    assert.equal(p.element("start").disabled, true);
    assert.equal(p.element("save-settings").disabled, true);
    assert.equal(p.element("autostart").disabled, true);
    settle();
    await first;
    assert.equal(p.element("check").disabled, false, "failed command must restore controls");
    assert.match(p.element("notice").textContent, /操作失败/);
  }
  {
    const p = panel();
    p.context.snapshot = state();
    p.run("render(snapshot)");
    p.context.fetch = async () => ({ok: false, status: 500, json: async () => ({error: "启动项更新失败"})});
    p.element("autostart").checked = true;
    await p.element("autostart").listeners.change();
    assert.equal(p.element("autostart").checked, false, "failed startup update must show the last confirmed choice");
    assert.equal(p.element("autostart").disabled, false);
  }
  console.log("5 panel runtime scenarios passed");
}
main().catch(error => {console.error(error); process.exitCode = 1;});
