// 填空式提示词：句子里的词块对应结构化查询字段（场景、温区、价格上限）。
// 点词块弹出选项；最后一个词块可以直接打字。FitPrompt(root, { onSubmit(query), onChange(field, value) })
(function () {
  const OPTIONS = {
    场景: ["通勤办公", "创意通勤", "晚餐约会", "城市周末", "晚间活动", "艺廊看展", "校园日常"],
    温区: ["0–8℃", "8–15℃", "15–22℃", "22℃ 以上"],
    预算: ["不限", "单件 500 元以内", "单件 1500 元以内", "单件 3000 元以内"],
  };
  const DEFAULTS = { 场景: "通勤办公", 温区: "8–15℃", 预算: "不限" };

  function FitPrompt(root, opts = {}) {
    const values = { ...DEFAULTS };
    root.innerHTML = `
      <p class="pr-sentence" id="pr-sentence">
        帮我搭一套<span class="nb"><button type="button" class="chip" data-field="场景" aria-haspopup="listbox"></button>穿搭，</span><span class="nb"><button type="button" class="chip" data-field="温区" aria-haspopup="listbox"></button>，</span><span class="nb">预算<button type="button" class="chip" data-field="预算" aria-haspopup="listbox"></button>，</span>
        <span class="chip chip-free" role="textbox" contenteditable="plaintext-only" aria-label="补充细节"
              data-placeholder="补充身形、想避开的颜色"></span>
      </p>
      <div class="pr-actions">
        <label class="pr-upload" title="上传一张穿搭或单品图">
          <input type="file" accept="image/jpeg,image/png,image/webp" hidden>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 16.5V18a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-1.5M12 4v11m0-11-4 4m4-4 4 4"/></svg>
          <span class="pr-upload-text">传图</span>
        </label>
        <button type="button" class="pr-send" aria-label="发送">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h13m-5-6 6 6-6 6"/></svg>
        </button>
      </div>
      <div class="pr-menu" role="listbox" hidden></div>`;

    const chips = [...root.querySelectorAll(".chip[data-field]")];
    const free = root.querySelector(".chip-free");
    const menu = root.querySelector(".pr-menu");
    const upload = root.querySelector(".pr-upload input");
    let openChip = null;

    chips.forEach((c) => (c.innerHTML = '<span class="chip-text"></span>'));
    const paint = () => chips.forEach((c) => (c.firstChild.textContent = values[c.dataset.field]));

    function set(field, value, from) {
      values[field] = value;
      paint();
      const chip = chips.find((c) => c.dataset.field === field);
      chip.classList.remove("is-set");
      void chip.offsetWidth; // 重新触发「被填入」的动效
      chip.classList.add("is-set");
      opts.onChange && opts.onChange(field, value, from);
    }

    function open(chip) {
      const field = chip.dataset.field;
      const list = OPTIONS[field].includes(values[field])
        ? OPTIONS[field] : [values[field], ...OPTIONS[field]];
      menu.innerHTML = list
        .map((v) => `<button type="button" role="option" aria-selected="${v === values[field]}">${v}</button>`)
        .join("");
      menu.hidden = false;
      const r = chip.getBoundingClientRect();
      const host = root.getBoundingClientRect();
      menu.style.left = `${Math.max(0, r.left - host.left)}px`;
      openChip = chip;
      chip.setAttribute("aria-expanded", "true");
      menu.querySelector('[aria-selected="true"]')?.focus();
    }
    function close(refocus) {
      if (!openChip) return;
      menu.hidden = true;
      openChip.setAttribute("aria-expanded", "false");
      if (refocus) openChip.focus();
      openChip = null;
    }

    chips.forEach((c) => c.addEventListener("click", () => (openChip === c ? close(true) : open(c))));
    menu.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      set(openChip.dataset.field, b.textContent, "menu");
      close(true);
    });
    menu.addEventListener("keydown", (e) => {
      const items = [...menu.querySelectorAll("button")];
      const i = items.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
      if (e.key === "Escape") close(true);
    });
    document.addEventListener("pointerdown", (e) => {
      if (openChip && !menu.contains(e.target) && e.target !== openChip) close(false);
    });

    free.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); submit(); }
    });
    upload.addEventListener("change", () => {
      const f = upload.files[0];
      root.querySelector(".pr-upload-text").textContent = f ? "已选 1 张" : "传图";
      root.classList.toggle("has-image", !!f);
    });
    root.querySelector(".pr-send").addEventListener("click", submit);

    function submit() {
      const detail = free.textContent.trim();
      const text = `帮我搭一套${values.场景}穿搭，${values.温区}，预算${values.预算}${detail ? "，" + detail : ""}`;
      opts.onSubmit && opts.onSubmit({ ...values, detail, text });
    }

    paint();
    return { set, values };
  }

  // 卡片上的温区写法不统一（「单穿 10–18℃ / 叠穿 3–10℃」），取单穿那段填进词块。
  FitPrompt.tempOf = (s) => (s.match(/\d+–\d+℃/) || [s])[0];
  window.FitPrompt = FitPrompt;
})();
