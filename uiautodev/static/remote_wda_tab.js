(function () {
  "use strict";

  const ID = "remote-wda-container";
  const TAB_ID = "remote-wda-tab";
  const API = "/api/ios/remote";
  let originalPanels = [];

  function escapeHtml(value) {
    const node = document.createElement("span");
    node.textContent = value == null ? "" : String(value);
    return node.innerHTML;
  }

  async function request(path, options) {
    const response = await fetch(API + path, options);
    if (!response.ok) throw new Error(`请求失败（${response.status}）`);
    return response.json();
  }

  function setStatus(message, kind) {
    const status = document.querySelector("#remote-wda-status");
    if (!status) return;
    status.textContent = message;
    status.dataset.kind = kind || "info";
  }

  function card(device) {
    const title = device.alias || device.model || "远程 iOS 设备";
    const details = [device.model, device.version && `iOS ${device.version}`]
      .filter(Boolean)
      .join(" · ");
    return `
      <article class="remote-wda-card">
        <div class="remote-wda-card__signal" aria-hidden="true"></div>
        <div class="remote-wda-card__body">
          <h3>${escapeHtml(title)}</h3>
          <code>${escapeHtml(device.wda_url)}</code>
          <p>${escapeHtml(details || "设备信息将在下次探测时更新")}</p>
        </div>
        <div class="remote-wda-card__actions">
          <a class="remote-wda-button remote-wda-button--primary" href="/ios/${encodeURIComponent(device.serial)}">检查控件</a>
          <button class="remote-wda-button remote-wda-delete" type="button" data-serial="${escapeHtml(device.serial)}">删除</button>
        </div>
      </article>`;
  }

  async function loadDevices() {
    const grid = document.querySelector("#remote-wda-grid");
    if (!grid) return;
    grid.innerHTML = '<p class="remote-wda-empty">正在读取已保存的设备…</p>';
    try {
      const devices = await request("/list");
      grid.innerHTML = devices.length
        ? devices.map(card).join("")
        : '<div class="remote-wda-empty"><strong>还没有远程设备</strong><span>输入 WDA 地址，探测成功后即可从这里打开检查器。</span></div>';
    } catch (error) {
      grid.innerHTML = `<div class="remote-wda-empty"><strong>无法读取设备</strong><span>${escapeHtml(error.message)}</span></div>`;
    }
  }

  async function saveDevice(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button[type=submit]");
    const url = form.elements.url.value.trim();
    const alias = form.elements.alias.value.trim();
    button.disabled = true;
    setStatus("正在连接 WDA 并读取设备信息…", "loading");
    try {
      const result = await request("/add", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, alias: alias || null }),
      });
      if (!result.success) throw new Error(result.message || "保存失败");
      setStatus(`已保存 ${result.device.alias || result.device.wda_url}`, "success");
      form.elements.url.value = "";
      form.elements.alias.value = "";
      await loadDevices();
    } catch (error) {
      setStatus(`无法连接：${error.message}`, "error");
    } finally {
      button.disabled = false;
    }
  }

  async function deleteDevice(event) {
    const button = event.target.closest(".remote-wda-delete");
    if (!button) return;
    button.disabled = true;
    try {
      const result = await request(`/${encodeURIComponent(button.dataset.serial)}`, { method: "DELETE" });
      if (!result.success) throw new Error(result.message || "删除失败");
      setStatus("设备已删除", "success");
      await loadDevices();
    } catch (error) {
      setStatus(error.message, "error");
      button.disabled = false;
    }
  }

  function showRemote(tabsRoot) {
    const primePanels = tabsRoot.querySelector(".p-tabview-panels");
    originalPanels = primePanels
      ? Array.from(primePanels.children).filter((node) => node.id !== ID)
      : Array.from(tabsRoot.children).filter(
          (node) => node.id !== ID && !node.classList.contains("van-tabs__wrap")
        );
    originalPanels.forEach((node) => { node.dataset.remoteWdaDisplay = node.style.display; node.style.display = "none"; });
    document.getElementById(ID).hidden = false;
    const tab = document.getElementById(TAB_ID);
    tab.classList.add("van-tab--active");
    tab.setAttribute("aria-selected", "true");
    const primeHeader = tab.closest(".p-tabview-header");
    if (primeHeader) {
      primeHeader.classList.add("p-highlight");
      tabsRoot.querySelectorAll('[role="tab"]:not(#remote-wda-tab)').forEach(
        (nativeTab) => nativeTab.setAttribute("aria-selected", "false")
      );
      tabsRoot.querySelectorAll(".p-tabview-header:not(.remote-wda-prime-header)").forEach(
        (header) => header.classList.remove("p-highlight")
      );
    }
    loadDevices();
  }

  function restoreOriginal() {
    originalPanels.forEach((node) => { node.style.display = node.dataset.remoteWdaDisplay || ""; });
    const panel = document.getElementById(ID);
    const tab = document.getElementById(TAB_ID);
    if (panel) panel.hidden = true;
    if (tab) {
      tab.classList.remove("van-tab--active");
      tab.setAttribute("aria-selected", "false");
      tab.closest(".p-tabview-header")?.classList.remove("p-highlight");
    }
  }

  function install() {
    if (document.getElementById(TAB_ID)) return true;
    const vanNav = document.querySelector(".van-tabs__nav");
    const primeRoot = document.querySelector('[role="tablist"][data-pc-name="tabview"]');
    const tabsRoot = vanNav?.closest(".van-tabs") || primeRoot;
    if (!tabsRoot) return false;
    const primeNav = primeRoot?.querySelector(".p-tabview-nav");
    const nav = vanNav || primeNav;
    if (!nav) return false;

    if (!document.documentElement.dataset.remoteWdaClickBound) {
      document.documentElement.dataset.remoteWdaClickBound = "true";
      document.addEventListener("click", (event) => {
        const remoteTab = event.target.closest(`#${TAB_ID}`);
        if (!remoteTab) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        const root = remoteTab.closest('[data-pc-name="tabview"], .van-tabs');
        if (root) showRemote(root);
      }, true);
    }

    const tab = document.createElement("button");
    tab.id = TAB_ID;
    tab.type = "button";
    tab.className = primeRoot
      ? "p-tabview-nav-link p-tabview-header-action remote-wda-tab"
      : "van-tab remote-wda-tab";
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-selected", "false");
    tab.setAttribute("aria-controls", ID);
    tab.setAttribute("tabindex", "0");
    tab.innerHTML = primeRoot
      ? '<span class="flex">🌐 远程 WDA</span>'
      : '<span class="van-tab__text">🌐 远程 WDA</span>';
    tab.onclick = (event) => {
      event.preventDefault();
      event.stopPropagation();
      showRemote(tabsRoot);
    };
    if (primeRoot) {
      const header = document.createElement("li");
      header.className = "p-tabview-header remote-wda-prime-header";
      header.setAttribute("role", "presentation");
      header.appendChild(tab);
      nav.insertBefore(header, nav.querySelector(".p-tabview-ink-bar"));
    } else {
      nav.appendChild(tab);
    }
    nav.addEventListener("click", (event) => {
      if (!event.target.closest(`#${TAB_ID}`)) restoreOriginal();
    });

    const panel = document.createElement("section");
    panel.id = ID;
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", TAB_ID);
    if (primeRoot) panel.classList.add("p-tabview-panel");
    panel.hidden = true;
    panel.innerHTML = `
      <style>
        #${ID}{--wda-ink:#17233c;--wda-muted:#68738a;--wda-line:#dce3ee;--wda-blue:#2474ff;padding:28px clamp(16px,4vw,48px);color:var(--wda-ink);font-family:inherit;background:linear-gradient(180deg,#f7faff 0,#fff 220px)}
        .remote-wda-tab{border:0;background:transparent;font:inherit;cursor:pointer}.remote-wda-shell{max-width:1080px;margin:auto}.remote-wda-head{display:flex;gap:24px;align-items:end;justify-content:space-between;margin-bottom:24px}.remote-wda-head h2{font-size:24px;margin:0 0 5px}.remote-wda-head p{margin:0;color:var(--wda-muted)}
        .remote-wda-form{display:grid;grid-template-columns:minmax(220px,2fr) minmax(160px,1fr) auto;gap:12px;padding:18px;background:#fff;border:1px solid var(--wda-line);border-radius:12px;box-shadow:0 10px 30px rgba(27,54,93,.07)}.remote-wda-field{display:grid;gap:6px}.remote-wda-field span{font-size:12px;font-weight:600;color:var(--wda-muted)}.remote-wda-field input{height:42px;padding:0 12px;border:1px solid #c8d2e2;border-radius:8px;font:inherit;color:var(--wda-ink)}
        .remote-wda-button{min-height:40px;padding:0 15px;border:1px solid #c8d2e2;border-radius:8px;background:#fff;color:var(--wda-ink);font:inherit;font-weight:600;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;cursor:pointer}.remote-wda-button--primary{background:var(--wda-blue);border-color:var(--wda-blue);color:#fff}.remote-wda-button:disabled{opacity:.55;cursor:wait}.remote-wda-button:focus-visible,.remote-wda-field input:focus-visible,.remote-wda-tab:focus-visible{outline:3px solid rgba(36,116,255,.3);outline-offset:2px}
        #remote-wda-status{min-height:22px;margin:12px 2px;color:var(--wda-muted);font-size:13px}#remote-wda-status[data-kind=error]{color:#b42318}#remote-wda-status[data-kind=success]{color:#087a55}.remote-wda-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:14px}.remote-wda-card{position:relative;display:grid;gap:16px;padding:20px;background:#fff;border:1px solid var(--wda-line);border-radius:12px}.remote-wda-card__signal{position:absolute;top:20px;right:20px;width:9px;height:9px;border-radius:50%;background:#18a875;box-shadow:0 0 0 4px #e3f7ef}.remote-wda-card h3{margin:0 24px 8px 0;font-size:17px}.remote-wda-card code{display:block;overflow-wrap:anywhere;color:#31527d;font-size:12px}.remote-wda-card p{margin:8px 0 0;color:var(--wda-muted);font-size:13px}.remote-wda-card__actions{display:flex;gap:8px}.remote-wda-empty{grid-column:1/-1;display:grid;gap:6px;padding:34px;text-align:center;color:var(--wda-muted);border:1px dashed #c8d2e2;border-radius:12px}.remote-wda-empty strong{color:var(--wda-ink)}
        @media(max-width:720px){.remote-wda-head{display:block}.remote-wda-form{grid-template-columns:1fr}.remote-wda-button--primary{height:44px}}
        @media(prefers-reduced-motion:no-preference){.remote-wda-card{transition:transform .18s ease,box-shadow .18s ease}.remote-wda-card:hover{transform:translateY(-2px);box-shadow:0 12px 28px rgba(27,54,93,.09)}}
      </style>
      <div class="remote-wda-shell">
        <header class="remote-wda-head"><div><h2>远程 WDA</h2><p>连接同一网络中的 WebDriverAgent，无需 USB。</p></div></header>
        <form class="remote-wda-form">
          <label class="remote-wda-field"><span>WDA 地址</span><input name="url" type="text" inputmode="url" required placeholder="http://10.209.28.186:8100"></label>
          <label class="remote-wda-field"><span>设备别名（可选）</span><input name="alias" type="text" placeholder="例如：测试机 15 Pro"></label>
          <button class="remote-wda-button remote-wda-button--primary" type="submit">探测并保存</button>
        </form>
        <p id="remote-wda-status" role="status" aria-live="polite"></p>
        <div id="remote-wda-grid" class="remote-wda-grid"></div>
      </div>`;
    panel.querySelector("form").addEventListener("submit", saveDevice);
    panel.querySelector("#remote-wda-grid").addEventListener("click", deleteDevice);
    const panelHost = primeRoot.querySelector(".p-tabview-panels") || tabsRoot;
    panelHost.appendChild(panel);
    return true;
  }

  if (!install()) {
    const observer = new MutationObserver(() => { if (install()) observer.disconnect(); });
    observer.observe(document.documentElement, { childList: true, subtree: true });
  }
})();
