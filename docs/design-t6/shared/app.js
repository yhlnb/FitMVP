// 三个变体共用的页面流程：首页入口轮播 → 点卡预填词块 → 发送 → 结果（同一个轮播 + 单品卡）。
// 变体在 window.VARIANT 里提供 layout / renderCard / unit / onPrefill / onResults。
(function () {
  const V = window.VARIANT;
  const { entrances, results } = window.FIT;
  const IMG = (w, sha) => `../../../build/images/${w}/${sha}.webp`;
  const $ = (s) => document.querySelector(s);

  const ANSWER = [
    "秋天晚餐约会、12–20℃，库里有三套能对上，按贴合程度排：",
    "**方案一：#072 复古西装** 深棕正肩三扣西装配同色直筒西裤，上下同色拉出一条竖线；领口敞开的蓝白竖条纹衬衫把脸周提亮。四件单品见下方卡片。",
    "**方案二：#067 极简西装** 橄榄棕三粒扣直身西装配打褶阔腿西裤，里面是立领衬衫，不用系领带，适合不太正式的餐厅。",
    "**方案三：#085 复古西部** 黑色宽松长大衣罩红黑格衬衫，这套的温区偏低（6–14℃），夜里降温更稳；12℃ 以上可以把大衣搭在手上。",
    "这几件大多还没有价格和链接，预算条件暂时保证不了。哪里不对直接说，比如想更正式，或者不想要棕色。",
  ];

  const lookCard = (lk) => {
    const el = V.renderCard(lk, IMG);
    el.setAttribute("aria-label", `#${lk.id} ${lk.style}，${lk.scene}，${lk.temp}`);
    return el;
  };

  const prompt = FitPrompt($("#prompt"), {
    onChange: (field, value, from) => V.onChipSet && V.onChipSet(field, value, from),
    onSubmit: showResults,
  });

  const carousel = FitCarousel($("#carousel"), {
    items: entrances,
    render: lookCard,
    layout: V.layout,
    unit: () => V.unit(),
    reach: V.reach,
    label: "穿搭入口",
    describe: (lk) => `#${lk.id} ${lk.style}，${lk.scene}`,
    onFocus: (lk) => V.onFocus && V.onFocus(lk),
    onActivate: (lk) => {
      if (document.body.dataset.view === "results") return;
      prompt.set("场景", lk.scene.split(" / ")[0], "card");
      prompt.set("温区", FitPrompt.tempOf(lk.temp), "card");
      V.onPrefill && V.onPrefill(lk);
      $("#prompt .chip-free").focus();
    },
  });

  function renderAnswer(text) {
    const box = $("#answer-body");
    box.replaceChildren();
    $("#answer-query").textContent = text;
    let i = 0;
    const next = () => {
      if (i >= ANSWER.length) return;
      const p = document.createElement("p");
      p.innerHTML = ANSWER[i++].replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
      box.append(p);
      gsap.from(p, { opacity: 0, y: 6, duration: 0.5, ease: "power2.out" });
      setTimeout(next, 420);
    };
    next();
  }

  const CROP = { 外套: "50% 34%", 内搭: "50% 28%", 下装: "50% 70%", 鞋履: "50% 94%" };
  function renderItems() {
    const rail = $("#items");
    rail.replaceChildren(
      ...results.items.map((it) => {
        const lk = results.looks.find((l) => l.id === it.look);
        const a = document.createElement("article");
        a.className = "item";
        const price = it.price ? `${it.price} ${it.currency}` : "价格待补";
        const link = it.link ? "商品页" : "链接待补";
        a.innerHTML = `
          <div class="item-img"><img src="${IMG(480, lk.img)}" alt="" style="transform-origin:${CROP[it.cat] || "50% 50%"}" loading="lazy"></div>
          <div class="item-meta">
            <p class="item-cat">${it.cat}<span>${it.id}</span></p>
            <h3 class="item-name">${it.name}</h3>
            <p class="item-price${it.price ? "" : " is-pending"}">${price}${it.synthetic ? '<em>示意</em>' : ""}</p>
            ${it.link ? `<a class="item-link" href="#" onclick="return false">${link}</a>` : `<span class="item-link is-pending">${link}</span>`}
          </div>`;
        return a;
      })
    );
  }

  function showResults(query) {
    document.body.dataset.view = "results";
    renderAnswer(query.text);
    carousel.setItems(results.looks);
    renderItems();
    V.onResults && V.onResults([...document.querySelectorAll("#carousel .rc-card")], [...document.querySelectorAll("#items .item")]);
    window.scrollTo({ top: 0 });
  }

  $("#back").addEventListener("click", () => {
    document.body.dataset.view = "home";
    carousel.setItems(entrances);
    V.onHome && V.onHome();
  });

  document.body.dataset.view = "home";
  V.onReady && V.onReady(carousel);
})();
