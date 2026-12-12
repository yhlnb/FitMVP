// FitMVP 评测标注台：在 Chromium 里直接读写 eval/ 下的 JSON。
// 数据格式见 web/README.md。只写 eval/gold/ 与 eval/cases/，不碰其他目录。
"use strict";

const GUIDE_DIMS = ["视觉解析准度", "意图与痛点匹配", "审美与搭配逻辑", "去 AI 味"];
const INTENT_DIMS = ["期望概念"];
const INTENT_COMPARE = ["输入领域", "输出领域", "清晰度", "任务", "锚点", "硬约束", "明说痛点"];
const GOLD_COLS = {
  "guide-gold": ["编号", "意图", "入口", "问题", "硬约束", "明说痛点", "期望行为", "库内覆盖要求", "来源", "状态"],
  "intent-gold": ["编号", "问题", "输入领域", "输出领域", "清晰度", "任务", "锚点", "硬约束", "明说痛点", "期望概念 / 备注", "来源", "状态"],
};
const VIEW_LABEL = { "guide-run": "导购运行", "intent-run": "意图运行", "guide-gold": "导购金标准", "intent-gold": "意图金标准", summary: "汇总" };

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const idNum = (id) => parseInt(String(id).replace(/\D/g, ""), 10) || 0;
const byId = (a, b) => idNum(a) - idNum(b) || String(a).localeCompare(String(b));
const isReal = (src) => String(src || "").startsWith("真实");

const S = {
  repo: null,        // 仓库根目录句柄（选根目录时才有，用来读原图）
  evalDir: null,     // eval/ 句柄
  gold: { "guide-gold": {}, "intent-gold": {} },
  rounds: { "guide-run": [], "intent-run": [] },
  runs: {},          // runs[view][round] = { files: {id: obj}, report }
  view: "guide-run",
  round: { "guide-run": "", "intent-run": "" },
  onlyTodo: false,
  src: "",
  split: "",         // 划分筛选：""、"dev"、"test"
  current: {},       // current[view] = id
  focusDim: 0,
  voids: {},         // 本次会话改判前的旧印：voids["view|round|id|dim"] = [true/false…]
  goldDirty: false,
  pending: new Map(),
  imgCache: new Map(),
};

/* ---------- 文件系统 ---------- */

async function dirAt(base, path, create = false) {
  let d = base;
  for (const part of path.split("/").filter(Boolean)) d = await d.getDirectoryHandle(part, { create });
  return d;
}
async function tryDir(base, path) {
  try { return await dirAt(base, path); } catch { return null; }
}
async function readJsonDir(dir) {
  const out = {};
  if (!dir) return out;
  for await (const [name, h] of dir.entries()) {
    if (h.kind !== "file" || !name.endsWith(".json") || name.startsWith("_")) continue;
    try { out[name.slice(0, -5)] = JSON.parse(await (await h.getFile()).text()); }
    catch (e) { out[name.slice(0, -5)] = { __error: `JSON 解析失败：${e.message}` }; }
  }
  return out;
}
async function readJson(dir, name) {
  try { return JSON.parse(await (await (await dir.getFileHandle(name)).getFile()).text()); } catch { return null; }
}
async function listDirs(dir) {
  const out = [];
  if (!dir) return out;
  for await (const [name, h] of dir.entries()) if (h.kind === "directory" && !name.startsWith(".")) out.push(name);
  return out.sort((a, b) => b.localeCompare(a, "zh", { numeric: true }));
}
async function writeJson(dir, name, obj) {
  const fh = await dir.getFileHandle(name, { create: false });
  const w = await fh.createWritable();
  await w.write(JSON.stringify(obj, null, 2) + "\n");
  await w.close();
}

const DB = {
  open: () => new Promise((res, rej) => {
    const r = indexedDB.open("fitmvp-annotator", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("kv");
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  }),
  async get(k) { const db = await this.open(); return new Promise((res) => { const q = db.transaction("kv").objectStore("kv").get(k); q.onsuccess = () => res(q.result); q.onerror = () => res(null); }); },
  async set(k, v) { const db = await this.open(); return new Promise((res) => { const t = db.transaction("kv", "readwrite"); t.objectStore("kv").put(v, k); t.oncomplete = res; t.onerror = res; }); },
};

async function attach(handle) {
  let evalDir = null, repo = null;
  if (await tryDir(handle, "gold")) evalDir = handle;
  else if ((evalDir = await tryDir(handle, "eval")) && await tryDir(evalDir, "gold")) repo = handle;
  else throw new Error("这个文件夹里找不到 eval/gold/。请选 FitMVP 仓库根目录，或其中的 eval/ 文件夹。");
  S.repo = repo; S.evalDir = evalDir;
  await DB.set("root", handle);
  await loadAll();
}

async function loadAll() {
  const g = S.evalDir;
  S.gold["guide-gold"] = await readJsonDir(await tryDir(g, "gold/guide"));
  S.gold["intent-gold"] = await readJsonDir(await tryDir(g, "gold/intent"));
  S.rounds["guide-run"] = await listDirs(await tryDir(g, "cases/guide"));
  S.rounds["intent-run"] = await listDirs(await tryDir(g, "cases/intent"));
  for (const v of ["guide-run", "intent-run"]) {
    if (!S.rounds[v].includes(S.round[v])) S.round[v] = S.rounds[v][0] || "";
    if (S.round[v]) await loadRound(v, S.round[v]);
  }
  if (!S.round["guide-run"] && S.round["intent-run"]) S.view = "intent-run";
  if (!S.round["guide-run"] && !S.round["intent-run"]) S.view = "guide-gold";
  $("#gate").hidden = true;
  for (const el of [".views", ".tools"]) $(el).hidden = false;
  $("#work").hidden = false; $("#status").hidden = false;
  render();
}

async function loadRound(view, round) {
  const dir = await tryDir(S.evalDir, `cases/${view === "guide-run" ? "guide" : "intent"}/${round}`);
  S.runs[view] ??= {};
  S.runs[view][round] = { dir, files: await readJsonDir(dir), report: dir ? await readJson(dir, "_report.json") : null };
}

/* ---------- 数据访问 ---------- */

const dimsOf = (view) => (view === "guide-run" ? GUIDE_DIMS : INTENT_DIMS);
const runData = (view) => S.runs[view]?.[S.round[view]];
const goldFor = (view, id) => S.gold[view === "guide-run" ? "guide-gold" : "intent-gold"][id];

// 这道题判不判某一维：导购题只有「入口」以「图片」开头才判视觉解析准度（与 validate_ids.py 一致）
function applies(view, id, dim) {
  if (view !== "guide-run" || dim !== "视觉解析准度") return true;
  return String(goldFor(view, id)?.["入口"] || "").startsWith("图片");
}

// 人工判定：true / false / null（未判）/ "na"（这道题不判这一维）
function verdicts(view, id) {
  const v = runData(view)?.files[id]?.label?.["判定"] || {};
  return dimsOf(view).map((d) => (!applies(view, id, d) ? "na" : v[d] === true ? true : v[d] === false ? false : null));
}

// judge 判定：只认 _report.json 里校验通过的（引文核对过），没有报告时不显示
function judgeOf(view, id) {
  const j = runData(view)?.report?.results?.[id]?.judge;
  const raw = runData(view)?.files[id]?.judge;
  return { valid: j?.valid || {}, problems: j?.problems || [], reasons: raw?.["理由"] || {}, version: raw?.["版本"] || j?.["版本"] || "", stale: !!raw && !j };
}

function items(view) {
  let ids, src;
  if (view === "guide-gold" || view === "intent-gold") {
    ids = Object.keys(S.gold[view]);
    src = (id) => S.gold[view][id]?.["来源"];
  } else {
    const r = runData(view);
    ids = r ? Object.keys(r.files) : [];
    src = (id) => goldFor(view, id)?.["来源"];
  }
  ids.sort(byId);
  return ids.filter((id) => {
    if (S.src === "真实" && !isReal(src(id))) return false;
    if (S.src === "合成" && isReal(src(id))) return false;
    if (S.split && (view.endsWith("-gold") ? S.gold[view][id] : goldFor(view, id))?.["划分"] !== S.split) return false;
    if (S.onlyTodo) {
      if (view.endsWith("-gold")) return S.gold[view][id]?.["状态"] !== "已确认";
      return verdicts(view, id).some((x) => x === null);
    }
    return true;
  });
}

/* ---------- 保存 ---------- */

function setStatus(text, cls = "") {
  const el = $("#save-state");
  el.textContent = text; el.className = cls;
}
function queueSave(key, fn) {
  clearTimeout(S.pending.get(key));
  setStatus("保存中…");
  S.pending.set(key, setTimeout(async () => {
    S.pending.delete(key);
    try { await fn(); setStatus(`已保存 · ${new Date().toLocaleTimeString("zh-CN", { hour12: false })}`, "saved"); }
    catch (e) { setStatus(`保存失败：${e.message}。检查文件夹权限后再试。`, "err"); }
  }, 350));
}

function saveRun(view, id) {
  const r = runData(view);
  const obj = r.files[id];
  obj.label ??= {};
  obj.label["标注时间"] = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  queueSave(`${view}|${id}`, () => writeJson(r.dir, `${id}.json`, obj));
}

/* ---------- 渲染 ---------- */

function render() {
  for (const b of document.querySelectorAll(".views button")) b.setAttribute("aria-selected", String(b.dataset.view === S.view));
  const isRun = S.view.endsWith("-run");
  const roundSel = $("#round");
  $(".round").hidden = !isRun;
  if (isRun) {
    roundSel.innerHTML = S.rounds[S.view].map((r) => `<option ${r === S.round[S.view] ? "selected" : ""}>${esc(r)}</option>`).join("") || "<option>还没有轮次</option>";
    roundSel.disabled = !S.rounds[S.view].length;
  }
  $("#f-todo").hidden = S.view === "summary";
  $("#f-todo").textContent = S.view.endsWith("-gold") ? "只看待确认" : "只看未判定";
  $("#f-todo").setAttribute("aria-pressed", String(S.onlyTodo));
  $("#export").disabled = S.view === "summary" ? !hasAnyRun() : false;
  renderKeys();
  if (S.view === "summary") { $("#rail").hidden = true; $("#work").style.gridTemplateColumns = "1fr"; renderSummary(); return; }
  $("#rail").hidden = false; $("#work").style.gridTemplateColumns = "";
  const list = items(S.view);
  if (!list.includes(S.current[S.view])) S.current[S.view] = list[0];
  renderRail(list);
  renderMain();
}

function renderRail(list) {
  const v = S.view;
  const rail = $("#rail");
  let head;
  if (v.endsWith("-gold")) {
    const all = Object.values(S.gold[v]);
    const todo = all.filter((x) => x["状态"] !== "已确认").length;
    head = `<div class="grp"><span><b>${v === "guide-gold" ? "导购题" : "意图题"}</b> <span class="num">${all.length}</span> 道</span><span class="num">待确认 ${todo}</span></div>`;
  } else {
    const r = runData(v);
    const all = r ? Object.values(r.files) : [];
    const todo = (r ? Object.keys(r.files) : []).filter((id) => verdicts(v, id).some((x) => x === null)).length;
    head = `<div class="grp"><span><b>${esc(S.round[v] || "—")}</b> <span class="num">${all.length}</span> 道</span><span class="num">未判定 ${todo}</span></div>`;
  }
  const rows = list.map((id) => {
    let q, badge;
    if (v.endsWith("-gold")) {
      const g = S.gold[v][id];
      q = g?.["问题"] ?? g?.__error;
      badge = `<span class="seal-mini ${g?.["状态"] === "已确认" ? "ok" : ""}" title="${esc(g?.["状态"])}">${g?.["状态"] === "已确认" ? "确" : ""}</span>`;
    } else {
      const o = runData(v).files[id];
      q = goldFor(v, id)?.["问题"] ?? o?.query ?? "";
      badge = `<span class="dots">${verdicts(v, id).map((x) => `<span class="dot ${x === true ? "ok" : x === false ? "no" : x === "na" ? "na" : ""}"></span>`).join("")}</span>`;
    }
    return `<button class="row" data-id="${esc(id)}" aria-current="${id === S.current[v]}"><span class="eye"></span><span class="id num">${esc(id)}</span><span class="q">${esc(q)}</span>${badge}</button>`;
  }).join("");
  rail.innerHTML = head + (rows || `<p class="rail-empty">${S.onlyTodo ? "这个筛选下没有题了。" : "没有题目。"}</p>`);
  rail.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
}

function renderMain() {
  const v = S.view, id = S.current[v], main = $("#main");
  if (v.endsWith("-run") && !S.round[v]) { main.innerHTML = emptyRuns(v); return; }
  if (!id) { main.innerHTML = `<div class="empty"><h2>没有可显示的题</h2><p>${S.onlyTodo ? "全部判完了。关掉「只看未判定 / 只看待确认」可以回看。" : "这个视图里还没有题目文件。"}</p></div>`; return; }
  if (v.endsWith("-gold")) main.innerHTML = goldCard(v, id);
  else if (v === "guide-run") {
    const vs = verdicts(v, id);
    while (vs[S.focusDim] === "na" && S.focusDim < vs.length - 1) S.focusDim++; // 文字题跳过视觉解析准度
    main.innerHTML = guideCard(id);
  }
  else main.innerHTML = intentCard(id);
  main.scrollTop = 0;
  hydrateImages(main);
}

function emptyRuns(v) {
  const kind = v === "guide-run" ? "guide" : "intent";
  const ex = v === "guide-run" ? "RC01.json" : "G01.json";
  return `<div class="empty"><h2>还没有${VIEW_LABEL[v]}结果</h2>
    <p>跑完一轮后，把每题的结果放进 <code>eval/cases/${kind}/R1/${ex}</code> 这样的位置，再运行：</p>
    <p><code>python3 scripts/validate_ids.py report eval/cases/${kind}/R1/</code></p>
    <p>然后刷新页面，点「继续上次的文件夹」。文件格式见 <code>web/README.md</code>。</p></div>`;
}

function metaLine(parts) {
  return `<div class="meta">${parts.filter(Boolean).map((p) => `<span>${p}</span>`).join("")}</div>`;
}
const dash = (s) => (s && s !== "—" ? s : "");

function guideCard(id) {
  const r = runData("guide-run"), o = r.files[id], g = goldFor("guide-run", id) || {};
  if (o.__error) return errCard(id, o.__error);
  const rep = r.report?.results?.[id];
  const ids = [...(o.look_ids || []).map((x) => `#${x}`), ...(o.item_ids || []), ...(o.anchor_item_ids || []).map((x) => `锚 ${x}`)];
  return `<article class="tag">
    ${metaLine([`<span class="num">${esc(id)}${g["意图"] ? " · " + esc(g["意图"]) : ""}</span>`, esc(g["入口"]), g["来源"] && `来源 ${esc(g["来源"])}`, g["划分"] && esc(g["划分"]), esc(g["状态"]), dash(g["硬约束"]) && `硬约束 ${esc(g["硬约束"])}`, dash(g["明说痛点"]) && `痛点 ${esc(g["明说痛点"])}`])}
    <h1>${esc(g["问题"] || o.query || id)}</h1>
    <div class="split">
      <div><div class="lab">期望行为</div><div class="text">${esc(g["期望行为"] || "金标准里没有这道题")}</div>
        ${dash(g["库内覆盖要求"]) ? `<div class="lab" style="margin-top:14px">库内覆盖要求</div><div class="text">${esc(g["库内覆盖要求"])}</div>` : ""}</div>
      <div class="line"></div>
      <div><div class="lab">模型回答 · ${esc(S.round["guide-run"])}</div><div class="text">${answerHtml(o.answer)}</div>
        ${ids.length ? `<div class="ids">${ids.map((x) => `<span>${esc(x)}</span>`).join("")}</div>` : ""}</div>
    </div>
    ${scriptLine(rep, r.report)}
    ${judgeRows("guide-run", id, o)}
    ${noteBox(o)}
  </article>`;
}

function intentCard(id) {
  const r = runData("intent-run"), o = r.files[id], g = goldFor("intent-run", id) || {};
  if (o.__error) return errCard(id, o.__error);
  const rep = r.report?.results?.[id];
  const fmt = (x) => {
    if (x == null || x === "") return "—";
    if (Array.isArray(x)) return x.length ? x.join("、") : "—";
    if (typeof x === "object") return Object.keys(x).length ? Object.entries(x).map(([k, v]) => `${k}=${Array.isArray(v) ? v.join("/") : v}`).join("；") : "—";
    return String(x);
  };
  const rows = INTENT_COMPARE.map((f) => {
    const out = f === "硬约束" ? (o.constraints ?? o["硬约束"]) : o[f];
    const res = rep?.fields?.[f];
    const ok = res ? res.ok : null;
    // 不一致时只标出金标准里没有的那几段
    const goldText = String(g[f] ?? "").replace(/\s/g, "");
    const shown = ok === false
      ? fmt(out).split(/([、；])/).map((t) => (/^[、；]$/.test(t) || goldText.includes(t.replace(/\s/g, "")) ? esc(t) : `<span class="diff">${esc(t)}</span>`)).join("")
      : esc(fmt(out));
    return `<div class="k">${f}</div><div>${esc(g[f] ?? "—")}</div><div class="mid">${ok === null ? "" : `<span class="mark ${ok ? "" : "no"}" title="${esc(res.msg)}" aria-label="${ok ? "一致" : "不一致"}"></span>`}</div><div>${shown}</div>`;
  }).join("");
  return `<article class="tag">
    ${metaLine([`<span class="num">${esc(id)}</span>`, g["来源"] && `来源 ${esc(g["来源"])}`, g["划分"] && esc(g["划分"]), esc(g["状态"])])}
    <h1>${esc(g["问题"] || id)}</h1>
    <div class="fields"><div class="head"></div><div class="head">金标准</div><div class="head"></div><div class="head">模型输出 · ${esc(S.round["intent-run"])}</div>${rows}</div>
    <div class="split" style="margin-top:4px"><div><div class="lab">期望概念 / 备注</div><div class="text">${esc(g["期望概念 / 备注"] || "—")}</div></div><div class="line"></div>
      <div><div class="lab">模型推断</div><div class="text">${esc(fmt(o.inferred ?? o["推断"] ?? o["期望概念"]))}</div></div></div>
    ${scriptLine(rep, r.report)}
    ${judgeRows("intent-run", id, o)}
    ${noteBox(o)}
  </article>`;
}

function errCard(id, msg) {
  return `<article class="tag"><h1>${esc(id)}</h1><p class="text" style="margin:16px 0 0 26px;color:var(--no)">${esc(msg)}。修好文件后刷新页面。</p></article>`;
}

function scriptLine(rep, report) {
  if (!report) return `<div class="script">脚本判定：<b>还没有报告</b>，运行 <code>validate_ids.py report</code> 生成</div>`;
  if (!rep) return `<div class="script">脚本判定：<b>报告里没有这道题</b>（报告生成于 ${esc(report.generated_at)}），重跑 report</div>`;
  const why = rep.error || (rep.reasons || []).join("；") || Object.entries(rep.fields || {}).filter(([, v]) => !v.ok).map(([k, v]) => `${k}：${v.msg}`).join("；");
  return `<div class="script">脚本判定：<b class="${rep.pass ? "pass" : "fail"}">${rep.pass ? "通过" : rep.label || "不通过"}</b>${why ? `<span>${esc(why)}</span>` : ""}</div>`;
}

function angle(id, dim, val) {
  let h = 0;
  for (const c of `${id}${dim}${val}`) h = (h * 31 + c.charCodeAt(0)) | 0;
  return (h % 13) - 9; // -9°…3°
}

// judge 的判定只在人工判过这一维之后才显示，避免先看 judge 再判、一致率虚高
function judgeTag(view, id, d, human) {
  if (view !== "guide-run") return "";
  const j = judgeOf(view, id);
  if (!(d in j.valid) && !j.problems.some((p) => p.includes(`「${d}」`)) && !j.stale) return "";
  if (human === null) return `<div class="jg hidden">judge 已判，你判完后显示</div>`;
  if (j.stale) return `<div class="jg">有 judge 结果，重跑 <code>validate_ids.py report</code> 后显示</div>`;
  if (!(d in j.valid)) return `<div class="jg void-j">judge 这一维作废：${esc(j.problems.find((p) => p.includes(`「${d}」`)))}</div>`;
  const jv = j.valid[d], clash = jv !== human;
  return `<div class="jg ${clash ? "clash" : ""}"><b class="${jv ? "okc" : "noc"}">judge ${jv ? "合" : "否"}</b>${clash ? "<span class=\"flag\">与你不同</span>" : ""}<span>${esc(j.reasons[d] || "")}</span><span class="ver">${esc(j.version)}</span></div>`;
}

function judgeRows(view, id, o) {
  const dims = dimsOf(view);
  const vs = verdicts(view, id);
  const why = o.label?.["理由"] || {};
  return `<div class="judge">${dims.map((d, i) => {
    if (vs[i] === "na") return `<div class="j na" data-dim="${i}"><span class="d">${dims.length > 1 ? `<span class="num">${i + 1}</span>` : ""}${esc(d)}</span><span class="na-note">文字题不判这一维</span><span></span></div>`;
    const vk = `${view}|${S.round[view]}|${id}|${d}`;
    const old = (S.voids[vk] || []).map((x, n) => `<span class="void ${x ? "ok" : "no"}" style="--r:${angle(id, d, n + 7)}deg" title="本次会话改判前的「${x ? "合" : "否"}」" aria-label="已作废的旧判定：${x ? "合" : "否"}">${x ? "合" : "否"}</span>`).join("");
    return `<div class="j ${i === S.focusDim ? "focus" : ""}" data-dim="${i}">
      <span class="d">${dims.length > 1 ? `<span class="num">${i + 1}</span>` : ""}${esc(d)}</span>
      <input class="why" data-dim="${i}" value="${esc(why[d] || "")}" placeholder="${vs[i] === false ? "写一句为什么不达标" : "理由（可空）"}" aria-label="${esc(d)} 的理由">
      <span class="seals">${old}
        <button class="seal ok ${vs[i] === true ? "on" : ""}" data-dim="${i}" data-val="1" style="--r:${angle(id, d, 1)}deg" aria-pressed="${vs[i] === true}" aria-label="${esc(d)}：合（达标）">合</button>
        <button class="seal no ${vs[i] === false ? "on" : ""}" data-dim="${i}" data-val="0" style="--r:${angle(id, d, 0)}deg" aria-pressed="${vs[i] === false}" aria-label="${esc(d)}：否（不达标）">否</button>
      </span>${judgeTag(view, id, d, vs[i])}</div>`;
  }).join("")}</div>`;
}

function noteBox(o) {
  return `<div class="note"><span class="lab">备注</span><textarea id="note" rows="1" placeholder="整题的备注，比如该记成 Badcase 的原因">${esc(o.label?.["备注"] || "")}</textarea></div>`;
}

function goldCard(v, id) {
  const g = S.gold[v][id];
  if (g.__error) return errCard(id, g.__error);
  const cols = GOLD_COLS[v].filter((c) => !["编号", "状态", "问题"].includes(c));
  const confirmed = g["状态"] === "已确认";
  return `<article class="tag">
    ${metaLine([`<span class="num">${esc(id)}</span>`, `来源 ${esc(g["来源"])}`, g["划分"] && `划分 ${esc(g["划分"])}`, esc(g["状态"])])}
    <h1>${esc(g["问题"])}</h1>
    <div class="edit">
      <label for="f-问题">问题</label><textarea id="f-问题" data-col="问题" rows="1">${esc(g["问题"])}</textarea>
      ${cols.map((c) => `<label for="f-${esc(c)}">${esc(c)}</label><textarea id="f-${esc(c)}" data-col="${esc(c)}" rows="1">${esc(g[c])}</textarea>`).join("")}
    </div>
    <div class="gold-actions">
      <button class="btn" id="confirm">${confirmed ? "改回待确认" : "确认此题"}</button>
      <span class="state-seal">状态 <span class="seal ${confirmed ? "ok on" : ""}" style="--r:${angle(id, "状态", 1)}deg;width:40px;height:40px;font-size:14px" aria-hidden="true">${confirmed ? "确" : "待"}</span></span>
    </div>
  </article>`;
}

/* 回答文本：保留换行，支持 **粗体**、`代码`、![说明](路径) 图片 */
function answerHtml(text) {
  if (!text) return `<span style="color:var(--ink-2)">结果文件里没有 answer 字段</span>`;
  return esc(text)
    .replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, alt, p) => `<img alt="${alt}" data-src="${p}">`)
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
}

async function hydrateImages(root) {
  for (const img of root.querySelectorAll("img[data-src]")) {
    const p = img.dataset.src.replace(/^\.?\//, "");
    if (!S.repo || /^https?:/.test(p)) { img.replaceWith(Object.assign(document.createElement("code"), { textContent: p })); continue; }
    try {
      if (!S.imgCache.has(p)) {
        const parts = p.split("/"), name = parts.pop();
        const fh = await (await dirAt(S.repo, parts.join("/"))).getFileHandle(name);
        S.imgCache.set(p, URL.createObjectURL(await fh.getFile()));
      }
      img.src = S.imgCache.get(p);
    } catch { img.replaceWith(Object.assign(document.createElement("code"), { textContent: `找不到图：${p}` })); }
  }
}

/* ---------- 汇总与导出 ---------- */

function hasAnyRun() { return ["guide-run", "intent-run"].some((v) => S.round[v]); }

function tally(view) {
  const r = runData(view);
  if (!r) return null;
  const dims = dimsOf(view);
  const groups = { 真实: {}, 合成: {} };
  for (const k of Object.keys(groups)) for (const d of [...dims, "全部达标"]) groups[k][d] = { ok: 0, no: 0, todo: 0 };
  let script = { 真实: [0, 0], 合成: [0, 0] };
  const agree = Object.fromEntries(dims.map((d) => [d, { both: 0, same: 0 }]));
  for (const [id, o] of Object.entries(r.files)) {
    if (o.__error) continue;
    if (S.split && goldFor(view, id)?.["划分"] !== S.split) continue;
    const g = isReal(goldFor(view, id)?.["来源"]) ? "真实" : "合成";
    const vs = verdicts(view, id);
    const jv = judgeOf(view, id).valid;
    dims.forEach((d, i) => {
      if (vs[i] === "na") return;
      groups[g][d][vs[i] === true ? "ok" : vs[i] === false ? "no" : "todo"]++;
      if (typeof vs[i] === "boolean" && d in jv) { agree[d].both++; agree[d].same += jv[d] === vs[i]; }
    });
    groups[g]["全部达标"][vs.includes(false) ? "no" : vs.includes(null) ? "todo" : "ok"]++;
    const rep = r.report?.results?.[id];
    if (rep) script[g][rep.pass ? 0 : 1]++;
  }
  return { dims, groups, script, agree };
}

function renderSummary() {
  const main = $("#main");
  const block = (view) => {
    const t = tally(view);
    if (!t) return `<h2>${VIEW_LABEL[view]}</h2><p>还没有轮次。</p>`;
    const withJudge = view === "guide-run";
    const rows = [...t.dims, "全部达标"].map((d) => `<tr><td>${esc(d)}</td>${["真实", "合成"].map((g) => {
      const c = t.groups[g][d];
      return `<td class="n okc">${c.ok}</td><td class="n noc">${c.no}</td><td class="n">${c.todo}</td>`;
    }).join("")}${withJudge ? `<td class="n">${t.agree[d] ? `${t.agree[d].same} / ${t.agree[d].both}` : ""}</td>` : ""}</tr>`).join("");
    return `<h2>${VIEW_LABEL[view]} · ${esc(S.round[view])}${S.split ? ` · 只看 ${esc(S.split)}` : ""}</h2>
      <table><tr><th>维度</th><th>真实 · 合</th><th>真实 · 否</th><th>真实 · 未判</th><th>合成 · 合</th><th>合成 · 否</th><th>合成 · 未判</th>${withJudge ? "<th>judge 一致 / 都判过</th>" : ""}</tr>${rows}
      <tr><td>脚本判定</td><td class="n okc">${t.script["真实"][0]}</td><td class="n noc">${t.script["真实"][1]}</td><td></td><td class="n okc">${t.script["合成"][0]}</td><td class="n noc">${t.script["合成"][1]}</td><td></td>${withJudge ? "<td></td>" : ""}</tr></table>`;
  };
  main.innerHTML = `<div class="sum"><p>通过率以真实题为准；合成题只是种子。改轮次请到对应的运行视图里切换。judge 是否「可信」看 <code>validate_ids.py agreement</code>（跨轮次、只算 dev）。</p>${block("guide-run")}${block("intent-run")}</div>`;
}

function exportData() {
  const v = S.view;
  const stamp = new Date().toISOString().slice(0, 10);
  let data, name;
  if (v.endsWith("-gold")) {
    data = Object.keys(S.gold[v]).sort(byId).map((id) => S.gold[v][id]);
    name = `${v}-${stamp}.json`;
  } else if (v === "summary") {
    data = { exported_at: new Date().toISOString(), "导购运行": { round: S.round["guide-run"], ...tally("guide-run") }, "意图运行": { round: S.round["intent-run"], ...tally("intent-run") } };
    name = `summary-${stamp}.json`;
  } else {
    const r = runData(v);
    if (!r) return;
    data = { round: S.round[v], exported_at: new Date().toISOString(), cases: Object.keys(r.files).sort(byId).map((id) => {
      const o = r.files[id], g = goldFor(v, id) || {}, vs = verdicts(v, id), rep = r.report?.results?.[id];
      return { 编号: id, 问题: g["问题"], 来源: g["来源"], 划分: g["划分"], 金标准状态: g["状态"], 脚本判定: rep ? rep.pass : null,
        判定: Object.fromEntries(dimsOf(v).map((d, i) => [d, vs[i] === "na" ? "不适用" : vs[i]])), 理由: o.label?.["理由"] || {}, 备注: o.label?.["备注"] || "",
        ...(v === "guide-run" ? { judge: judgeOf(v, id).valid } : {}) };
    }) };
    name = `${v}-${S.round[v]}-${stamp}.json`;
  }
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })), download: name });
  a.click(); URL.revokeObjectURL(a.href);
  setStatus(`已导出 ${name}`, "saved");
}

/* ---------- 交互 ---------- */

function stamp(dimIdx, val) {
  const v = S.view, id = S.current[v];
  if (!v.endsWith("-run") || !id) return;
  const o = runData(v).files[id];
  if (o.__error) return;
  const d = dimsOf(v)[dimIdx];
  if (!applies(v, id, d)) return;
  o.label ??= {}; o.label["判定"] ??= {};
  const prev = o.label["判定"][d];
  const next = prev === val ? null : val; // 再按一次同一枚章 = 撤销
  if (prev === true || prev === false) {
    const vk = `${v}|${S.round[v]}|${id}|${d}`;
    if (next !== null) (S.voids[vk] ??= []).push(prev);
  }
  const cur = { ...o.label["判定"], [d]: next };
  o.label["判定"] = Object.fromEntries(dimsOf(v).filter((x) => cur[x] === true || cur[x] === false).map((x) => [x, cur[x]]));
  saveRun(v, id);
  const dims = dimsOf(v);
  if (next !== null && dimIdx < dims.length - 1) S.focusDim = dimIdx + 1;
  renderRail(items(v)); renderMain();
  if (next !== null) $(`.seal[data-dim="${dimIdx}"][data-val="${val ? 1 : 0}"]`)?.classList.add("press");
}

function move(step, onlyTodo = false) {
  const list = items(S.view);
  if (!list.length) return;
  let i = list.indexOf(S.current[S.view]);
  for (let n = 0; n < list.length; n++) {
    i = (i + step + list.length) % list.length;
    const id = list[i];
    if (!onlyTodo || (S.view.endsWith("-run") ? verdicts(S.view, id).some((x) => x === null) : S.gold[S.view][id]?.["状态"] !== "已确认")) break;
  }
  S.current[S.view] = list[i]; S.focusDim = 0;
  renderRail(list); renderMain();
}

async function saveGold(v, id, col, value, ta) {
  const err = ta.nextElementSibling?.classList.contains("err") ? ta.nextElementSibling : null;
  const fail = (msg) => {
    ta.classList.add("bad");
    if (err) err.textContent = msg; else ta.insertAdjacentHTML("afterend", `<div class="err">${esc(msg)}</div>`);
  };
  if (/[|\n]/.test(value)) return fail("不能有竖线 | 或换行：Markdown 表格会被弄坏。");
  if (col === "来源" && !/^(合成|真实·\d{4}-\d{2}-\d{2})$/.test(value)) return fail("来源只能是「合成」或「真实·YYYY-MM-DD」。");
  ta.classList.remove("bad"); err?.remove();
  const g = S.gold[v][id];
  if (g[col] === value) return;
  g[col] = value;
  S.goldDirty = true; $("#banner").hidden = false;
  const dir = await dirAt(S.evalDir, `gold/${v === "guide-gold" ? "guide" : "intent"}`);
  queueSave(`${v}|${id}`, () => writeJson(dir, `${id}.json`, g));
  if (col === "问题") { $(".tag h1").textContent = value; renderRail(items(v)); }
}

function renderKeys() {
  const run = S.view.endsWith("-run");
  const k = (s) => `<kbd>${s}</kbd>`;
  $("#keys").innerHTML = S.view === "summary" ? "" : run
    ? `${S.view === "guide-run" ? `${k("1")}–${k("4")} 选维度 · ` : ""}${k("T")} 合 · ${k("F")} 否 · ${k("J")}${k("K")} 上下题 · ${k("N")} 下一道未判定 · ${k("/")} 写理由`
    : `${k("J")}${k("K")} 上下题 · ${k("N")} 下一道待确认 · ${k("⌘")}${k("↵")} 确认此题`;
}

document.addEventListener("click", async (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.view) { S.view = t.dataset.view; S.focusDim = 0; render(); return; }
  if (t.classList.contains("row")) { S.current[S.view] = t.dataset.id; S.focusDim = 0; renderRail(items(S.view)); renderMain(); return; }
  if (t.classList.contains("seal") && t.dataset.dim) { S.focusDim = +t.dataset.dim; stamp(+t.dataset.dim, t.dataset.val === "1"); return; }
  if (t.id === "confirm") {
    const v = S.view, id = S.current[v], g = S.gold[v][id];
    g["状态"] = g["状态"] === "已确认" ? "待确认" : "已确认";
    S.goldDirty = true; $("#banner").hidden = false;
    const dir = await dirAt(S.evalDir, `gold/${v === "guide-gold" ? "guide" : "intent"}`);
    queueSave(`${v}|${id}`, () => writeJson(dir, `${id}.json`, g));
    renderRail(items(v)); renderMain(); return;
  }
  if (t.id === "f-todo") { S.onlyTodo = !S.onlyTodo; render(); return; }
  if (t.id === "export") { exportData(); return; }
  if (t.id === "banner-copy") { await navigator.clipboard?.writeText($("#banner-cmd").textContent); setStatus("命令已复制", "saved"); return; }
  if (t.id === "banner-close") { $("#banner").hidden = true; return; }
});

document.addEventListener("change", async (e) => {
  if (e.target.id === "round") { S.round[S.view] = e.target.value; await loadRound(S.view, e.target.value); render(); }
  if (e.target.id === "f-src") { S.src = e.target.value; render(); }
  if (e.target.id === "f-split") { S.split = e.target.value; render(); }
});

document.addEventListener("focusout", (e) => {
  const ta = e.target;
  if (ta.matches?.(".edit textarea")) saveGold(S.view, S.current[S.view], ta.dataset.col, ta.value.trim(), ta);
  if (ta.matches?.(".why") || ta.id === "note") {
    const v = S.view, id = S.current[v], o = runData(v)?.files[id];
    if (!o) return;
    o.label ??= {};
    if (ta.id === "note") { if ((o.label["备注"] || "") === ta.value.trim()) return; o.label["备注"] = ta.value.trim(); }
    else {
      const d = dimsOf(v)[+ta.dataset.dim];
      o.label["理由"] ??= {};
      if ((o.label["理由"][d] || "") === ta.value.trim()) return;
      if (ta.value.trim()) o.label["理由"][d] = ta.value.trim(); else delete o.label["理由"][d];
    }
    saveRun(v, id);
  }
});

document.addEventListener("keydown", (e) => {
  const typing = e.target.matches?.("input, textarea, select");
  if (e.target.matches?.(".edit textarea") && e.key === "Enter") { e.preventDefault(); if (e.metaKey || e.ctrlKey) $("#confirm")?.click(); else e.target.blur(); return; }
  if (typing) { if (e.key === "Escape") e.target.blur(); return; }
  if (!S.evalDir || e.metaKey || e.ctrlKey || e.altKey) {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && S.view.endsWith("-gold")) { e.preventDefault(); $("#confirm")?.click(); }
    return;
  }
  const run = S.view.endsWith("-run");
  const k = e.key.toLowerCase();
  if (k === "j" || e.key === "ArrowDown") { e.preventDefault(); move(1); }
  else if (k === "k" || e.key === "ArrowUp") { e.preventDefault(); move(-1); }
  else if (k === "n") { e.preventDefault(); move(1, true); }
  else if (run && /^[1-4]$/.test(e.key) && +e.key <= dimsOf(S.view).length) { S.focusDim = +e.key - 1; renderMain(); }
  else if (run && (k === "t" || k === "f")) { e.preventDefault(); stamp(S.focusDim, k === "t"); }
  else if (run && k === "/") { e.preventDefault(); $(`.why[data-dim="${S.focusDim}"]`)?.focus(); }
});

/* ---------- 启动 ---------- */

async function boot() {
  const note = $("#gate-note");
  if (!("showDirectoryPicker" in window)) {
    note.textContent = "这个浏览器不支持直接读写本地文件夹。请用 Chrome、Edge 或 Arc 打开。";
    note.className = "gate-note err"; $("#pick").disabled = true; return;
  }
  const saved = await DB.get("root").catch(() => null);
  if (saved) { $("#resume").hidden = false; $("#resume").textContent = `继续上次的文件夹：${saved.name}`; }
  $("#pick").onclick = async () => {
    try { await attach(await showDirectoryPicker({ id: "fitmvp-eval", mode: "readwrite" })); }
    catch (e) { if (e.name !== "AbortError") { note.textContent = e.message; note.className = "gate-note err"; } }
  };
  $("#resume").onclick = async () => {
    try {
      if ((await saved.requestPermission({ mode: "readwrite" })) !== "granted") throw new Error("没有拿到读写权限，请重新选择文件夹。");
      await attach(saved);
    } catch (e) { note.textContent = e.message; note.className = "gate-note err"; }
  };
}

window.addEventListener("beforeunload", (e) => { if (S.pending.size) { e.preventDefault(); e.returnValue = ""; } });
window.__annotator = { S, attach, render }; // 调试用
boot();
