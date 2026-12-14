// 首页：性别切换、Daydream 式输入框、短语示例、3D 展品带。
(function () {
  const $ = (s) => document.querySelector(s);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- 侧栏 ---------- */
  const shell = $("#shell"), toggle = $("#side-toggle"), scrim = $("#scrim");
  function setSide(open) {
    shell.dataset.side = open ? "open" : "closed";
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "收起侧栏" : "展开侧栏");
    scrim.hidden = !open;
  }
  toggle.addEventListener("click", () => setSide(shell.dataset.side !== "open"));
  scrim.addEventListener("click", () => setSide(false));
  $("#side-close").addEventListener("click", () => { setSide(false); toggle.focus(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setSide(false); });

  /* ---------- 示例：跟着性别切换，点了直接发送 ---------- */
  const EXAMPLES = {
    女: ["过膝羊毛大衣", "看展穿什么", "粗针毛衣怎么搭", "约会晚饭，别太正式", "帮我收拾去东京的行李"],
    男: ["宽肩西装", "北京出差 0℃", "工装夹克怎么搭", "周末逛街", "帮我收拾去东京的行李"],
  };
  const eg = $("#eg");
  let gender = localStorage.getItem("fit.gender") === "男" ? "男" : "女";

  function paintExamples(animate) {
    const draw = () => {
      const pill = (t) => {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = t;
        b.addEventListener("click", () => submit(t));
        return b;
      };
      // 固定排成上 3 下 2。
      const rows = [EXAMPLES[gender].slice(0, 3), EXAMPLES[gender].slice(3)].map((ts) => {
        const r = document.createElement("div");
        r.className = "eg-row";
        r.append(...ts.map(pill));
        return r;
      });
      eg.replaceChildren(...rows);
      if (animate && !reduce) gsap.from(eg.querySelectorAll("button"), { opacity: 0, y: 6, duration: .5, stagger: .04, ease: "expo.out" });
    };
    if (animate && !reduce) gsap.to(eg.querySelectorAll("button"), { opacity: 0, duration: .15, onComplete: draw });
    else draw();
  }

  document.querySelectorAll(".seg button").forEach((b) => {
    b.setAttribute("aria-checked", String(b.dataset.g === gender));
    b.addEventListener("click", () => {
      if (b.dataset.g === gender) return;
      gender = b.dataset.g;
      localStorage.setItem("fit.gender", gender);
      document.querySelectorAll(".seg button").forEach((x) => x.setAttribute("aria-checked", String(x === b)));
      paintExamples(true);
    });
  });
  paintExamples(false);

  /* ---------- 输入框 ---------- */
  const q = $("#q"), send = $("#send"), file = $("#file");
  const attached = $("#attached"), attachedName = $("#attached-name");
  const sync = () => {
    send.disabled = !q.value.trim() && !file.files.length;
    q.style.height = "auto";
    q.style.height = Math.min(q.scrollHeight, 180) + "px";
  };
  q.addEventListener("input", sync);
  q.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!send.disabled) submit(q.value); }
  });
  file.addEventListener("change", () => {
    const f = file.files[0];
    attached.hidden = !f;
    attachedName.textContent = f ? f.name : "";
    sync();
  });
  $("#attached-x").addEventListener("click", () => { file.value = ""; attached.hidden = true; sync(); q.focus(); });
  $("#ask").addEventListener("submit", (e) => { e.preventDefault(); if (!send.disabled) submit(q.value); });

  function submit(text) {
    const t = text.trim() || "（只传了图）";
    $("#received").textContent = `已收到「${t}」（${gender}装）。对话页在下一轮设计。`;
  }

  // 占位文字像打字一样轮流出现几句完整的问法，用户一开始输入就停。
  const LINES = [
    "下周北京出差，0℃ 左右，要能进会议室",
    "周六去看展，想穿得素一点，单件不超过 1500",
    "第一次约会吃晚饭，不想穿得太正式",
    "我胯比较宽，想要一件能挡住的大衣",
  ];
  if (reduce) q.placeholder = LINES[0];
  else {
    let li = 0, ci = 0, dir = 1;
    (function tick() {
      if (q.value || document.activeElement === q && q.value) return setTimeout(tick, 600);
      const line = LINES[li];
      ci += dir;
      q.placeholder = line.slice(0, ci) || " ";
      let wait = dir > 0 ? 70 : 22;
      if (dir > 0 && ci >= line.length) { dir = -1; wait = 2200; }
      else if (dir < 0 && ci <= 0) { dir = 1; li = (li + 1) % LINES.length; wait = 400; }
      setTimeout(tick, wait);
    })();
  }

  /* ---------- 展品带 ---------- */
  const EX = window.EXHIBITS, N = EX.length;
  const band = $(".band");
  const R = () => Math.min(band.clientWidth * 0.36, 460);
  function layout(d) {
    const th = (d * 2 * Math.PI) / N;
    const depth = (Math.cos(th) + 1) / 2;
    return { x: R() * Math.sin(th), y: -(1 - Math.cos(th)) * 14, z: 0, ry: 0, s: 0.34 + 0.66 * Math.pow(depth, 1.6) };
  }
  function writeScene(ex) {
    q.value = `${ex.scene}，${ex.temp}，`;
    sync();
    q.focus();
    q.setSelectionRange(q.value.length, q.value.length);
  }
  const rc = FitCarousel($("#carousel"), {
    items: EX,
    label: "展品",
    unit: () => R() * 0.7,
    reach: 9,
    wheelAxis: "x",
    layout,
    render(ex) {
      const f = document.createElement("figure");
      f.className = "exhibit";
      f.innerHTML = `<img src="exhibits/cut/${ex.file}.webp" alt="${ex.title}：${ex.materials}" draggable="false">`;
      f.title = `把「${ex.scene}，${ex.temp}」写进输入框`;
      return f;
    },
    describe: (ex) => `${ex.title}，${ex.scene}`,
    onFocus(ex) {
      $("#cap-title").textContent = ex.title;
      $("#cap-meta").textContent = `${ex.scene} · ${ex.temp}`;
    },
    onActivate: writeScene,
  });

  // 唯一的入场动作：展品带从半圈外转进来。
  if (!reduce) {
    const s = { p: -2.2 };
    rc.setPos(s.p);
    gsap.to(s, { p: 0, duration: 1.6, ease: "expo.out", delay: .15, onUpdate: () => rc.setPos(s.p) });
  }
})();
