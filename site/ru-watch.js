(() => {
  "use strict";
  const data = window.TRACKER_DATA?.report?.ru_watch;
  if (!data?.sources?.length) return;
  const outer = document.createElement("section");
  const after = document.getElementById("feedHeading");
  if (!after) return;
  const el = (tag, content, parent) => {
    const node = document.createElement(tag);
    if (content) node.textContent = content;
    if (parent) parent.append(node);
    return node;
  };
  const link = (url, caption, parent) => {
    const a = el("a", caption, parent);
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "https:") {
        a.href = parsed.href; a.target = "_blank"; a.rel = "noopener noreferrer";
      }
    } catch (_) {}
    return a;
  };
  after.closest("section")?.before(outer);
  if (!outer.isConnected) after.before(outer);
  const show = () => {
    const zh = document.documentElement.lang.toLowerCase().startsWith("zh");
    const t = (z, e) => zh ? z : e;
    const status = {
      baseline: t("首次建基线", "Baseline"),
      changed: t("发现变化", "Changes detected"),
      no_change: t("已查，未见变化", "Checked, no change detected"),
      unavailable: t("未能核查", "Could not check"),
    };
    outer.replaceChildren();
    el("h2", t("俄罗斯｜固定来源核查", "Russia | Fixed-source checks"), outer);
    el("p", t("此处是少量本地原始来源。变化时间为程序发现时间，未核查不等于没有消息。",
      "Selected local primary sources. Timestamps are observation times; an unavailable source is not proof of no news."), outer);
    const states = el("ul", "", outer);
    for (const source of data.sources) {
      const row = el("li", "", states);
      link(source.url, source.label, row);
      el("span", " · " + (status[source.status] || source.status), row);
      if (source.last_success) el("small", " · " + t("最近成功：", "Last success: ") + source.last_success, row);
      if (source.reason) el("small", " · " + source.reason, row);
      if (source.sample_links?.length) {
        const details = el("details", "", row);
        el("summary", t("本次找到的公开条目（样本）", "Public links observed (sample)"), details);
        const links = el("ul", "", details);
        for (const s of source.sample_links) link(s.url, s.title, el("li", "", links));
      }
    }
    if (data.history?.length) {
      el("h3", t("最近发现的变化", "Recent changes observed"), outer);
      const history = el("ul", "", outer);
      for (const change of data.history.slice(0, 12)) {
        const row = el("li", "", history);
        el("time", change.detected_at + " · ", row);
        link(change.url, change.title, row);
        if (change.kind === "offer_changed") {
          const a = change.before || {}, b = change.after || {};
          const diff = [];
          for (const [key, label] of [["prices", t("页面金额", "Amounts")], ["dates", t("条款日期", "Offer dates")]]) {
            const prev = (a[key] || []).join(" / "), next = (b[key] || []).join(" / ");
            if (prev !== next) diff.push(label + ": " + (prev || "—") + " → " + (next || "—"));
          }
          if (JSON.stringify(a.terms) !== JSON.stringify(b.terms)) diff.push(t("条款文字有变化，见原页", "Terms changed; see original"));
          el("span", " · " + (diff.join(" · ") || t("页面标题有变化", "Page heading changed")), row);
        }
      }
    }
  };
  show();
  document.querySelectorAll("[data-lang]").forEach(b => b.addEventListener("click", show));
})();
