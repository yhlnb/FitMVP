// 展厅首页：展品摆在一圈环形展台上，转到正前方的那件配一张展签。
(function () {
  const EX = window.EXHIBITS;
  const N = EX.length;
  const $ = (s) => document.querySelector(s);
  const room = $(".room");
  const floor = $("#floor");

  // 展台尺寸跟着房间走：半径取房间宽度的一部分，地面椭圆压扁成透视。
  const geo = () => {
    const w = room.clientWidth;
    const h = room.clientHeight;
    const R = Math.min(w * (w < 760 ? 0.42 : 0.36), 620);
    const base = h * parseFloat(getComputedStyle(room).getPropertyValue("--base"));
    return { w, h, R, k: R * 0.17, base };
  };

  function layout(d) {
    const { R, k } = geo();
    const th = (d * 2 * Math.PI) / N;
    const depth = (Math.cos(th) + 1) / 2; // 1 = 正前方，0 = 正后方
    return { x: R * Math.sin(th), y: -(1 - Math.cos(th)) * k, z: 0, ry: 0, s: 0.3 + 0.7 * Math.pow(depth, 1.7) };
  }

  // 地面：一圈细线椭圆，外圈刻度随展台一起转，像唱盘的边。
  function drawFloor(pos) {
    const { w, h, R, k, base } = geo();
    floor.setAttribute("viewBox", `0 0 ${w} ${h}`);
    const cx = w / 2;
    const cy = base - k;
    let ticks = "";
    const T = N * 9;
    for (let i = 0; i < T; i++) {
      const th = ((i / 9 - pos) * 2 * Math.PI) / N;
      const c = Math.cos(th);
      const major = i % 9 === 0;
      const r0 = 1.012;
      const r1 = major ? 1.06 : 1.03;
      const x0 = cx + R * r0 * Math.sin(th), y0 = cy + k * r0 * c;
      const x1 = cx + R * r1 * Math.sin(th), y1 = cy + k * r1 * c;
      const o = (0.15 + 0.85 * ((c + 1) / 2)).toFixed(2);
      ticks += `<line x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}" opacity="${o}"${major ? ' class="major"' : ""}/>`;
    }
    floor.innerHTML =
      `<ellipse cx="${cx}" cy="${cy}" rx="${R}" ry="${k}"/>` +
      `<ellipse class="inner" cx="${cx}" cy="${cy}" rx="${R * 0.62}" ry="${k * 0.62}"/>` + ticks;
  }

  let current = EX[0];
  function showLabel(ex) {
    current = ex;
    $("#l-title").textContent = ex.title;
    $("#l-materials").textContent = ex.materials;
    $("#l-scene").textContent = `${ex.scene}，${ex.temp}`;
    $("#l-note").textContent = ex.note;
    gsap.fromTo("#label .l-a > *, #label .l-b > *", { opacity: 0, y: 4 }, { opacity: 1, y: 0, duration: 0.45, stagger: 0.04, ease: "power2.out" });
  }

  const prompt = FitPrompt($("#prompt"), {
    onChange(field) {
      const chip = document.querySelector(`.chip[data-field="${field}"]`);
      gsap.fromTo(chip, { "--ink": 1 }, { "--ink": 0, duration: 1.1, ease: "power2.out" });
    },
    onSubmit(q) {
      const r = $("#received");
      r.hidden = false;
      r.textContent = `已收下题目：「${q.text}」。结果页在下一轮设计。`;
    },
  });

  function take(ex) {
    prompt.set("场景", ex.scene, "card");
    prompt.set("温区", ex.temp, "card");
    $("#prompt .chip-free").focus();
  }

  FitCarousel($("#carousel"), {
    items: EX,
    label: "展台",
    unit: () => geo().R * 0.75,
    reach: 9,
    layout,
    render(ex) {
      const f = document.createElement("figure");
      f.className = "exhibit";
      f.innerHTML = `<img src="exhibits/cut/${ex.file}.webp" alt="展品：${ex.title}，${ex.materials}" draggable="false">`;
      return f;
    },
    describe: (ex) => ex.title,
    onFocus: showLabel,
    onActivate: take,
    onRender: drawFloor,
  });

  $("#l-take").addEventListener("click", () => take(current));
  window.addEventListener("resize", () => drawFloor(0));
})();
