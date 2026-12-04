"use strict";

(() => {
  const usage = document.querySelector("[data-task-usage]");
  if (usage) {
    usage.innerHTML = __TASK_USAGE_TABLE__;
    if (location.hash === "#task-usage") usage.closest("details").open = true;
  }
  const versions = __VERSION_CATALOG__;
  const demoRoot = new URL(".", document.currentScript.src);
  for (const list of document.querySelectorAll("[data-version-links]")) {
    for (const { version, title, live, baseline } of versions) {
      const link = document.createElement("a");
      const path = list.dataset.versionLinks === "baseline" ? baseline : live;
      if (!path) continue;
      link.href = new URL(path, demoRoot).href;
      link.textContent = version + " · " + title;
      if (new URL(link.href).pathname === location.pathname) {
        link.setAttribute("aria-current", "page");
      }
      list.append(link);
    }
  }
})();
