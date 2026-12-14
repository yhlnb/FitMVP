// 唱片式 3D 轮播：拖拽、滚轮、键盘切换，带惯性，停在整张卡上。
// 开了「减少动态效果」时退化成横向滚动列表。依赖 GSAP（window.gsap）。
// 用法：FitCarousel(root, { items, render(item, i) -> HTMLElement, layout(d) -> {x, z, ry, s},
//                          onFocus(item, i), onActivate(item, i), label, wheelAxis })
(function () {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

  function FitCarousel(root, opts) {
    const state = { pos: 0, items: [], cards: [], tween: null, wheelAcc: 0, wheelLock: 0 };
    const stage = document.createElement("div");
    stage.className = "rc-stage";
    const live = document.createElement("p");
    live.className = "rc-live";
    live.setAttribute("aria-live", "polite");
    root.classList.add("rc");
    root.setAttribute("role", "region");
    root.setAttribute("aria-roledescription", "轮播");
    root.setAttribute("aria-label", opts.label || "穿搭入口");
    root.tabIndex = 0;
    root.replaceChildren(stage, live);

    const n = () => state.items.length;
    const unit = () => (typeof opts.unit === "function" ? opts.unit() : opts.unit || 260);
    const wrap = (d) => {
      const len = n();
      if (opts.loop === false || len < 4) return d;
      d = ((d % len) + len) % len;
      return d > len / 2 ? d - len : d;
    };
    const current = () => ((Math.round(state.pos) % n()) + n()) % n();

    function setItems(items) {
      state.items = items;
      state.pos = 0;
      state.cards = items.map((item, i) => {
        const el = opts.render(item, i);
        el.classList.add("rc-card");
        el.setAttribute("role", "group");
        el.setAttribute("aria-roledescription", "卡片");
        el.dataset.index = i;
        return el;
      });
      stage.replaceChildren(...state.cards);
      root.classList.toggle("is-flat", reduce.matches);
      state.shown = -1;
      render();
      if (reduce.matches) announce();
    }

    function render() {
      if (reduce.matches) return;
      const focus = current();
      state.cards.forEach((el, i) => {
        const d = wrap(i - state.pos);
        const a = Math.abs(d);
        const t = opts.layout(d, a);
        el.style.transform =
          `translate3d(${t.x}px, ${t.y || 0}px, ${t.z}px) rotateY(${t.ry}deg) scale(${t.s})`;
        el.style.setProperty("--d", Math.min(a, 3).toFixed(3));
        el.style.zIndex = String(100 - Math.round(a * 10));
        el.style.visibility = a > (opts.reach || 3.2) ? "hidden" : "visible";
        el.classList.toggle("is-focus", i === focus && a < 0.5);
        el.setAttribute("aria-hidden", a > 2.5 ? "true" : "false");
      });
      opts.onRender && opts.onRender(state.pos);
      // 展品一转到正前方就换说明，不等动画停下。
      if (focus !== state.shown) announce();
    }

    function announce() {
      const i = current();
      state.shown = i;
      const item = state.items[i];
      if (!item) return;
      live.textContent = `第 ${i + 1} 张，共 ${n()} 张：${opts.describe ? opts.describe(item) : ""}`;
      opts.onFocus && opts.onFocus(item, i);
    }

    function goTo(target, duration) {
      if (state.tween) state.tween.kill();
            state.tween = gsap.to(state, {
        pos: target,
        duration: duration ?? 0.7,
        ease: "power3.out",
        onUpdate: render,
        onComplete: () => {
          state.pos = Math.round(state.pos);
          render();
        },
      });
    }
    const step = (k) => goTo(Math.round(state.pos) + k);

    // 拖拽：按卡宽换算位置，松手时按速度外推，再吸附到整张卡。
    let drag = null;
    root.addEventListener("pointerdown", (e) => {
      if (reduce.matches || e.button !== 0) return;
      if (e.target.closest("button, a, input")) return;
      if (state.tween) state.tween.kill();
      drag = { card: e.target.closest(".rc-card"), x: e.clientX, pos: state.pos, moved: false, samples: [[e.timeStamp, e.clientX]] };
      root.setPointerCapture(e.pointerId);
    });
    root.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x;
      if (Math.abs(dx) > 6) drag.moved = true;
      state.pos = drag.pos - dx / unit();
      drag.samples.push([e.timeStamp, e.clientX]);
      if (drag.samples.length > 6) drag.samples.shift();
      render();
    });
    const release = (e) => {
      if (!drag) return;
      const d = drag;
      drag = null;
      if (!d.moved) {
        if (d.card) clickCard(Number(d.card.dataset.index));
        return;
      }
      const [t0, x0] = d.samples[0];
      const [t1, x1] = d.samples[d.samples.length - 1];
      const v = (x1 - x0) / Math.max(t1 - t0, 16); // px / ms
      const fling = (-v * 280) / unit();
      const target = Math.round(state.pos + Math.max(-4, Math.min(4, fling)));
      goTo(target, 0.6 + Math.min(Math.abs(fling), 4) * 0.12);
    };
    root.addEventListener("pointerup", release);
    root.addEventListener("pointercancel", release);

    root.addEventListener(
      "wheel",
      (e) => {
        if (reduce.matches) return;
        const horiz = Math.abs(e.deltaX) > Math.abs(e.deltaY);
        // wheelAxis: "x" 时只接横向滚动，竖向滚动留给页面。
        if (opts.wheelAxis === "x" && !horiz) return;
        const delta = horiz ? e.deltaX : e.deltaY;
        e.preventDefault();
        state.wheelAcc += delta;
        if (Math.abs(state.wheelAcc) > 40 && e.timeStamp > state.wheelLock) {
          step(Math.sign(state.wheelAcc));
          state.wheelAcc = 0;
          state.wheelLock = e.timeStamp + 260;
        }
      },
      { passive: false }
    );

    root.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
      else if (e.key === "Enter" && e.target === root) {
        e.preventDefault();
        opts.onActivate && opts.onActivate(state.items[current()], current());
      }
    });

    // 焦点不在输入框里时，整页的左右方向键都能翻卡。
    document.addEventListener("keydown", (e) => {
      if (e.target.closest && e.target.closest("input, textarea, button, [contenteditable], .rc")) return;
      if (e.key === "ArrowRight") step(1);
      if (e.key === "ArrowLeft") step(-1);
    });

    function clickCard(i) {
      if (reduce.matches || i === current()) {
        opts.onActivate && opts.onActivate(state.items[i], i);
      } else {
        goTo(state.pos + wrap(i - state.pos));
      }
    }
    // 减少动态效果时没有拖拽，点击直接走这里。
    stage.addEventListener("click", (e) => {
      if (!reduce.matches) return;
      const card = e.target.closest(".rc-card");
      if (card) clickCard(Number(card.dataset.index));
    });

    reduce.addEventListener("change", () => setItems(state.items));
    window.addEventListener("resize", render);
    setItems(opts.items);
    const setPos = (p) => { if (state.tween) state.tween.kill(); state.pos = p; render(); };
    return { setItems, step, goTo, setPos, render, get index() { return current(); } };
  }

  window.FitCarousel = FitCarousel;
})();
