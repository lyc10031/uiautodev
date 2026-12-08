(() => {
  const menuSelector = ".p-menubar-end";
  const hiddenLabels = new Set([
    "桌面版",
    "Desktop",
    "登录",
    "Login",
    "Sign in",
    "设置",
    "Settings",
    "文档",
    "Docs",
    "Documentation",
    "定价",
    "Pricing",
    "GitHub",
    "登出",
    "Logout",
  ]);
  const hiddenHrefs = [
    "https://desktop.uiauto.dev",
    "https://www.yuque.com/codeskyblue/uiautodev",
    "https://github.com/codeskyblue/uiautodev",
  ];
  const hiddenPaths = new Set([
    "/about",
    "/forgot-password",
    "/login",
    "/pricing",
    "/register",
    "/vip",
  ]);

  const compact = (value) => value.replace(/\s+/g, "").toLowerCase();

  const shouldRemove = (element) => {
    const label = compact(element.innerText || element.textContent || "");
    if (label && [...hiddenLabels].some((item) => compact(item) === label)) {
      return true;
    }

    const href = element.getAttribute("href");
    if (!href) return false;

    const url = new URL(href, location.href);
    if (hiddenHrefs.some((prefix) => url.href.startsWith(prefix))) {
      return true;
    }
    return hiddenPaths.has(url.pathname);
  };

  const clean = () => {
    document.querySelectorAll(`${menuSelector} a, ${menuSelector} button`).forEach((element) => {
      if (!shouldRemove(element)) return;

      const target = element.closest("a,button") || element;
      const parent = target.parentElement;
      target.remove();
      if (parent && parent.childElementCount === 0) {
        parent.remove();
      }
    });
  };

  clean();
  new MutationObserver(clean).observe(document.body, {
    childList: true,
    subtree: true,
  });
})();
