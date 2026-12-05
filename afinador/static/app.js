import { setupMicrophone } from "./microphone.js";
import { setupResults } from "./results.js";
import { setupTakes } from "./takes-ui.js";
import { $, getJSON, setMessage } from "./ui.js";
import { setupWav } from "./wav-ui.js";

const PAGES = ["vivo", "wav", "tomas", "resultados"];
let activePage;

const microphone = setupMicrophone((file) => {
  navigate("wav");
  void wav.open(file, "micrófono");
});

const wav = setupWav(async (id) => {
  navigate("tomas");
  await takes.open(id);
  setMessage("takes-message", "Grabación guardada. Ya puedes registrar sus lecturas.", "ok");
});

const takes = setupTakes({
  onImport(id) {
    wav.clear();
    wav.choose(id);
    navigate("wav");
    $("pick-wav").focus();
  },
  onRecord(id) {
    wav.choose(id);
    navigate("vivo");
    $("start-mic").focus();
  },
});

const results = setupResults();

function showPage(page, focus = false) {
  if (activePage === page) return;
  if (activePage === "vivo") microphone.stop();
  if (activePage) $(`view-${activePage}`).querySelectorAll("audio").forEach((audio) => audio.pause());
  activePage = page;
  PAGES.forEach((name) => { $(`view-${name}`).hidden = name !== page; });
  document.querySelectorAll("[data-page]").forEach((nav) => {
    if (nav.dataset.page === page) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
  });
  if (page === "tomas") void takes.refresh();
  if (page === "resultados") void results.refresh();
  if (focus) {
    $("contenido").focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

function navigate(page) {
  if (location.hash !== `#${page}`) history.pushState(null, "", `#${page}`);
  showPage(page, true);
}

function fromHash(focus) {
  const requested = location.hash.slice(1);
  if (requested === "contenido" && activePage) return;
  showPage(PAGES.includes(requested) ? requested : "vivo", focus);
}

window.addEventListener("hashchange", () => fromHash(true));
fromHash(false);
getJSON("/api/configuracion").then((configuration) => {
  wav.configure(configuration);
  takes.configure(configuration);
}).catch((error) => setMessage("app-alert", error.message, "error"));
