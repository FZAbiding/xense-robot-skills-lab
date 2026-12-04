const rail = document.querySelector(".rail");
const menu = rail.querySelector("button");
document.documentElement.classList.add("enhanced");
function toggle(open) {
  menu.setAttribute("aria-expanded", String(open));
  rail.classList.toggle("open", open);
}
menu.onclick = () => toggle(menu.getAttribute("aria-expanded") !== "true");
rail.addEventListener("click", event => { if (event.target.closest("a")) toggle(false); });
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && rail.classList.contains("open")) { toggle(false); menu.focus(); }
});
function mark() {
  const links = [...rail.querySelectorAll("a")];
  for (const a of links) {
    a.removeAttribute("aria-current");
    if (a.href === location.href) {
      a.setAttribute("aria-current", location.hash ? "location" : "page");
      if (a.closest("details")) a.closest("details").open = true;
    }
  }
  const target = document.getElementById(location.hash.slice(1));
  if (target?.matches("details")) target.open = true;
}
mark();
window.addEventListener("hashchange", mark);
