const find = (id) => document.getElementById(id);
const form = find("generate");
const promptField = find("prompt");
const status = find("status");
const dialog = find("delivery");
const dialogStatus = find("dialog-status");
const pane = find("delivery-content");
const motion = matchMedia("(prefers-reduced-motion: reduce)");
const phone = find("phone-dialog");
const phoneVideo = find("phone-video");
const cards = find("cards");
const darkCards = find("dark-cards");
const renderMode = find("render-mode");
const published = new Map();
let scenes = [];
let current;
let base;
let exporting;
let tab = "agent";
let revision = 0;
let deliveryRevision = 0;
let pendingCopy = null;
let settings = {};

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

async function api(path, body) {
  const options = body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  } : {};
  const attempts = body ? 1 : 5;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const response = await fetch(path, options).catch(() => null);
    if (response?.headers.get("Content-Type")?.includes("application/json")) {
      const result = await response.json().catch(() => null);
      if (result) {
        if (!response.ok) throw new Error(result.error || "Ponyglyph could not complete the request.");
        return result;
      }
    }
    if (attempt + 1 < attempts) await new Promise(resolve => setTimeout(resolve, 1700));
  }
  throw new Error("Ponyglyph could not reach the studio server. Give it a moment and try again.");
}

function showStatus(element, message, error = false) {
  element.textContent = message;
  element.classList.toggle("error", error);
}

function asset(scene, name) {
  return scene.assets + name + (scene.key ? "?key=" + encodeURIComponent(scene.key) : "");
}

function playControl(video, button) {
  let visible = false;
  let intent = null;
  const update = () => {
    button.setAttribute("aria-label", video.paused ? "Play animation" : "Pause animation");
    button.querySelector("use").setAttribute("href", video.paused ? "#i-play" : "#i-pause");
  };
  const sync = () => {
    if (visible && !document.hidden && (intent ?? !motion.matches)) {
      video.play().catch(update);
    } else {
      video.pause();
      if (motion.matches && intent === null) video.classList.remove("ready");
    }
    update();
  };
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }, { threshold: .12 }).observe(video);
  document.addEventListener("visibilitychange", sync);
  motion.addEventListener("change", () => { intent = null; sync(); });
  button.addEventListener("click", () => { intent = video.paused; sync(); });
  video.addEventListener("loadeddata", sync);
  video.addEventListener("playing", () => { video.classList.add("ready"); update(); });
  video.addEventListener("pause", update);
  video.addEventListener("error", () => { video.classList.remove("ready"); update(); });
  return (url) => {
    video.classList.remove("ready");
    video.src = url;
    sync();
  };
}

const previewVideo = playControl(find("video"), find("play"));

function showScene(scene) {
  if (current?.id === scene.id) return;
  revision += 1;
  current = scene;
  const position = scenes.findIndex((example) => example.id === scene.id);
  find("position").textContent = position < 0 ? "Custom" : (position + 1) + " / " + scenes.length;
  showStatus(find("quick-status"), "");
  find("scene-label").textContent = scene.title;
  find("scene-description").textContent = scene.description || "Your custom ASCII landscape.";
  document.body.classList.toggle("copy-right", scene.crop < 50);
  document.body.style.setProperty("--crop", scene.crop + "%");
  find("scene").dataset.active = scene.id;
  find("poster").src = asset(scene, "poster.jpg");
  previewVideo(asset(scene, "loop.mp4"));
  find("sample-kicker").textContent = scene.kicker;
  const heading = find("sample-heading");
  heading.replaceChildren();
  scene.heading.split("|").forEach((line, index) => {
    if (index) heading.append(document.createElement("br"));
    heading.append(document.createTextNode(line));
  });
  syncSoundtrack(scene);
  for (const example of [...cards.children, ...darkCards.children]) {
    example.setAttribute("aria-pressed", String(scene.id === example.dataset.scene));
  }
  syncClips();
  syncPhone(scene);
}

function setBase(scene) {
  base = scene;
  find("editor-title").textContent = base ? "Customize this scene" : "Create a new scene";
  find("clear-base").textContent = base ? "Start new" : "Use current scene";
  promptField.placeholder = base ? "How should the scene change?" : "Describe the scene you want to create…";
}

function selectExample(scene) {
  showScene(scene);
  setBase(scene);
  if (form.getAttribute("aria-busy") !== "true") showStatus(status, "");
}

function makeCard(scene, repeated = false, chapter = false) {
  const card = node("button", "example");
  card.type = "button";
  if (repeated) {
    card.tabIndex = -1;
    card.setAttribute("aria-hidden", "true");
    card.addEventListener("mousedown", event => event.preventDefault());
  }
  card.dataset.scene = scene.id;
  card.setAttribute("aria-label", scene.title);
  card.setAttribute("aria-pressed", "false");
  card.style.setProperty("--crop", scene.crop + "%");
  const poster = node(chapter ? "img" : "video");
  if (chapter) {
    poster.src = asset(scene, "thumb.jpg");
    poster.alt = "";
    poster.loading = "lazy";
  } else {
    poster.poster = asset(scene, "thumb.jpg");
    poster.dataset.src = asset(scene, "preview.mp4");
    poster.preload = "none";
    poster.muted = poster.loop = poster.playsInline = true;
    poster.setAttribute("aria-hidden", "true");
    clipObserver.observe(poster);
  }
  const content = node("span", "example-copy");
  content.append(node("span", "example-name", scene.title), node("span", "example-description", scene.description));
  card.append(poster, content);
  card.addEventListener("click", () => {
    selectExample(scene);
    if (chapter) {
      const heading = find("scene-label");
      heading.tabIndex = -1;
      heading.focus({preventScroll: true});
      find("exhibit").scrollIntoView({behavior: motion.matches ? "instant" : "smooth"});
    }
  });
  return card;
}

function moveExample(direction) {
  if (!scenes.length) return;
  let index = scenes.findIndex((scene) => scene.id === current?.id);
  if (index < 0) index = direction < 0 ? 0 : -1;
  index = (index + direction + scenes.length) % scenes.length;
  selectExample(scenes[index]);
}

find("previous").addEventListener("click", () => moveExample(-1));
find("next").addEventListener("click", () => moveExample(1));

find("customize").addEventListener("click", () => {
  promptField.focus({preventScroll:true});
  find("compose").scrollIntoView({behavior: motion.matches ? "instant" : "smooth"});
});

const railToggle = find("rail-toggle");
let railPaused = motion.matches;
const visibleClips = new Set();
let playingClip = null;
function syncClips() {
  const selected = cards.querySelector('[aria-pressed="true"] video');
  const next = !railPaused && !document.hidden
    ? (visibleClips.has(selected) ? selected : visibleClips.values().next().value)
    : null;
  if (next !== playingClip) {
    playingClip?.pause();
    playingClip = next;
    if (next) {
      if (!next.hasAttribute("src")) next.src = next.dataset.src;
      next.play().catch(() => {});
    }
  }
  railToggle.setAttribute("aria-label", railPaused ? "Play carousel" : "Pause carousel");
  railToggle.querySelector("use").setAttribute("href", railPaused ? "#i-play" : "#i-pause");
}

const clipObserver = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (entry.intersectionRatio >= .65) visibleClips.add(entry.target);
    else visibleClips.delete(entry.target);
  }
  syncClips();
}, {threshold:[0,.65]});

const railPrev = find("rail-prev");
const railNext = find("rail-next");
const rail = find("examples");
const railSpeed = 29;
let loopWidth = 0;
let railSceneCount = 0;
let railVisible = false;
let railHovered = false;
let railHeld = false;
let manualUntil = 0;
let lastFrame = 0;
let remainder = 0;
let animationFrame = 0;

function moveRail(now) {
  animationFrame = 0;
  if (!railVisible || railPaused || document.hidden || !loopWidth) return;
  const elapsed = lastFrame ? Math.min(now - lastFrame, 40) : 0;
  lastFrame = now;
  if (!railHovered && !railHeld && !cards.matches(":focus-within") && now >= manualUntil) {
    remainder += railSpeed * elapsed / 1000;
    const distance = Math.floor(remainder);
    remainder -= distance;
    if (distance) cards.scrollLeft = (cards.scrollLeft + distance) % loopWidth;
  }
  animationFrame = requestAnimationFrame(moveRail);
}
function syncRailMotion() {
  cancelAnimationFrame(animationFrame);
  lastFrame = 0;
  animationFrame = railVisible && !railPaused && !document.hidden && loopWidth
    ? requestAnimationFrame(moveRail)
    : 0;
}

new ResizeObserver(() => {
  const first = cards.firstElementChild;
  const repeat = cards.children[railSceneCount];
  loopWidth = first && repeat ? repeat.getBoundingClientRect().left - first.getBoundingClientRect().left : 0;
  syncRailMotion();
}).observe(cards);

new IntersectionObserver(([entry]) => {
  railVisible = entry.isIntersecting;
  syncRailMotion();
}).observe(cards);

function deferRail() {
  manualUntil = performance.now() + 950;
}
function scrollRail(direction) {
  if (!loopWidth) return;
  deferRail();
  const step = loopWidth / railSceneCount;
  let left = cards.scrollLeft;
  // The repeated cards make either reset visually identical.
  if (direction < 0 && left < step) left += loopWidth;
  if (direction > 0 && left >= loopWidth) left -= loopWidth;
  cards.scrollLeft = left;
  cards.scrollBy({left: direction * step, behavior: motion.matches ? "instant" : "smooth"});
}
railPrev.addEventListener("click", () => scrollRail(-1));
railNext.addEventListener("click", () => scrollRail(1));
rail.addEventListener("pointerenter", event => { railHovered = event.pointerType !== "touch"; });
rail.addEventListener("pointerleave", () => { railHovered = false; });
cards.addEventListener("pointerdown", () => { railHeld = true; });
function releaseRail() {
  if (!railHeld) return;
  railHeld = false;
  deferRail();
}
window.addEventListener("pointerup", releaseRail);
window.addEventListener("pointercancel", releaseRail);
cards.addEventListener("wheel", deferRail, {passive: true});

function setRailPaused(paused) {
  railPaused = paused;
  syncClips();
  syncRailMotion();
}
railToggle.addEventListener("click", () => setRailPaused(!railPaused));
motion.addEventListener("change", () => setRailPaused(motion.matches));
document.addEventListener("visibilitychange", () => {
  syncClips();
  syncRailMotion();
});

const score = find("score");
score.volume = .38;
function syncSoundtrack(scene) {
  const track = scene.collection === "dark" ? "/dark-fantasy.mp3" : "/meadow.mp3";
  if (score.getAttribute("src") === track) return;
  const resume = !score.paused;
  score.src = track;
  if (resume) score.play().catch(syncMusic);
}
function syncMusic() {
  find("music-label").textContent = score.paused ? "Sound off" : "Sound on";
  find("music").setAttribute("aria-pressed", String(!score.paused));
}
find("music").addEventListener("click", async () => {
  if (score.paused) {
    try { await score.play(); }
    catch { find("music-label").textContent = "Retry sound"; }
  } else { score.pause(); }
});
score.addEventListener("playing", syncMusic);
score.addEventListener("pause", syncMusic);
cards.addEventListener("keydown", (event) => {
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  event.preventDefault();
  const card = event.target.closest(".example");
  const next = event.key === "ArrowLeft" ? card?.previousElementSibling : card?.nextElementSibling;
  if (next && next.tabIndex !== -1) next.focus();
});

let checkoutSession = new URLSearchParams(location.search).get("checkout")
  || sessionStorage.getItem("ponyglyph-checkout");
function syncRenderMode() {
  const paid = renderMode.value === "ai";
  find("mode-hint").textContent = paid
    ? (settings.generation ? (checkoutSession ? "Checkout received. Generate your paid scene." : "One AI render per purchase. See the price at Stripe Checkout.")
       : "Paid AI generation is currently unavailable.")
    : "Free edits change light, weather, or glyphs on an existing scene.";
  const label = paid && settings.generation && !checkoutSession ? "Continue to checkout" : "Generate background";
  find("generate-button").lastChild.textContent = " " + label;
}
renderMode.addEventListener("change", syncRenderMode);

function updateCounter() {
  find("counter").textContent = promptField.value.length + " / 1000";
}
promptField.addEventListener("input", updateCounter);
document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    if (!base && current) setBase(current);
    promptField.value = button.dataset.prompt;
    updateCounter();
    promptField.focus();
  });
});
find("clear-base").addEventListener("click", () => {
  setBase(base ? null : current);
  renderMode.value = base ? "local" : "ai";
  syncRenderMode();
  showStatus(status, base || settings.generation ? "" : "New scenes require a Runway connection. You can customize an example here.");
  promptField.focus();
});

function syncPhone(scene = current) {
  if (!phone.open || !scene) return;
  const poster = asset(scene, "poster.jpg");
  find("phone-poster").src = poster;
  if (motion.matches || find("video").paused) {
    phoneVideo.pause();
    phoneVideo.classList.remove("ready");
    return;
  }
  const loop = asset(scene, "loop.mp4");
  if (phoneVideo.getAttribute("src") !== loop) {
    phoneVideo.classList.remove("ready");
    phoneVideo.src = loop;
  }
  phoneVideo.play().catch(() => phoneVideo.classList.remove("ready"));
}

find("mobile").addEventListener("click", () => {
  if (!current) return;
  phone.showModal();
  syncPhone();
});
find("close-phone").addEventListener("click", () => phone.close());
phone.addEventListener("close", () => phoneVideo.pause());
phoneVideo.addEventListener("playing", () => phoneVideo.classList.add("ready"));
phoneVideo.addEventListener("error", () => phoneVideo.classList.remove("ready"));
motion.addEventListener("change", () => syncPhone());

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = promptField.value.trim();
  if (!prompt) {
    showStatus(status, "Describe the scene or the change you want.", true);
    promptField.focus();
    return;
  }
  const paid = renderMode.value === "ai";
  if (paid && !settings.generation) {
    showStatus(status, "Paid AI generation is currently unavailable.", true);
    return;
  }
  if (paid && !checkoutSession) {
    sessionStorage.setItem("ponyglyph-draft", JSON.stringify({prompt, base}));
    location.assign(settings.checkoutUrl);
    return;
  }
  const requestedRevision = revision;
  const button = find("generate-button");
  button.disabled = true;
  form.setAttribute("aria-busy", "true");
  showStatus(status, paid ? "Creating and rendering your ASCII loop. This can take a few minutes." : "Rendering your ASCII loop…");
  try {
    const job = await api("/api/generate", { prompt, base: base?.id, key: base?.key, mode: renderMode.value, checkout: paid ? checkoutSession : null });
    let result;
    do {
      await new Promise((resolve) => setTimeout(resolve, 1300));
      result = await api("/api/jobs/" + job.id + "?key=" + encodeURIComponent(job.key));
      if (result.state === "rendering") showStatus(status, "Rendering the ASCII loop…");
    } while (!result.scene);
    if (paid) {
      checkoutSession = null;
      sessionStorage.removeItem("ponyglyph-checkout");
      sessionStorage.removeItem("ponyglyph-draft");
      syncRenderMode();
    }
    if (requestedRevision === revision) {
      showScene(result.scene); find("exhibit").scrollIntoView({behavior: motion.matches ? "instant" : "smooth"});
      setBase(result.scene);
      showStatus(status, "Background ready.");
    } else {
      showStatus(status, "A background finished while you were exploring.");
      const preview = node("button", "button", "View result");
      preview.type = "button";
      preview.addEventListener("click", () => { showScene(result.scene); find("exhibit").scrollIntoView({behavior: motion.matches ? "instant" : "smooth"}); setBase(result.scene); showStatus(status, "Background ready."); });
      status.append(document.createTextNode(" "), preview);
    }
  } catch (error) {
    showStatus(status, error.message, true);
  } finally {
    button.disabled = false;
    form.removeAttribute("aria-busy");
  }
});

async function copy(text) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch {
      // Some embedded browsers allow selection-based copy only.
    }
  }
  const box = node("textarea");
  box.value = text;
  box.setAttribute("aria-label", "Text to copy");
  (dialog.open ? pane : find("main")).append(box);
  box.select();
  const copied = document.execCommand("copy");
  box.remove();
  if (!copied) throw new Error("Select the text in the export field and copy it.");
}

function action(label, handler, primary = false) {
  const button = node("button", "button" + (primary ? " primary" : ""), label);
  button.type = "button";
  button.addEventListener("click", async () => {
    showStatus(dialogStatus, "");
    try { await handler(); } catch (error) { showStatus(dialogStatus, error.message, true); }
  });
  return button;
}

function publicLink(scene) {
  return new URL("/s/" + scene.id, settings.publicOrigin || location.origin).href;
}

function promptFor(scene) {
  return "Add the exact ASCII background in this snapshot to the homepage hero:\n" + publicLink(scene) +
    "\n\nUse the supplied MP4 and poster as local project assets. If you can’t fetch the URL, ask me for the downloaded ZIP. Follow the project’s existing patterns and preserve the hero copy, layout, and buttons. Play the loop silently inline behind the content, use the poster for reduced motion or playback failure, and provide a way to pause the animation. Check the crop, text readability, and button interactions on desktop and mobile. Show me the changes for review.";
}

function codeFor(scene) {
  const url = publicLink(scene) + "/embed";
  const poster = publicLink(scene) + "/poster.jpg";
  return [
    "<!-- Paste inside your hero, before its content. Give the hero position:relative. -->",
    '<div class="ponyglyph-bg" style="position:absolute;inset:0;z-index:0;overflow:hidden;background:#161021 url(' + poster + ') ' + scene.crop + '% center/cover">',
    '  <iframe title="Decorative ASCII background" aria-hidden="true" tabindex="-1" sandbox="allow-scripts" src="' + url + '" style="position:absolute;inset:0;width:100%;height:100%;border:0;pointer-events:none"></iframe>',
    "</div>",
    '<button class="ponyglyph-pause" type="button" style="position:absolute;right:1rem;bottom:1rem;z-index:2" hidden>Pause background</button>',
    "<script>",
    "(() => {",
    "  const button = document.currentScript.previousElementSibling;",
    "  const frame = button.previousElementSibling.querySelector('iframe');",
    "  const motion = matchMedia('(prefers-reduced-motion: reduce)');",
    "  const sync = () => { button.hidden = motion.matches; };",
    "  motion.addEventListener('change', sync);",
    "  sync();",
    "  let paused = false;",
    "  button.addEventListener('click', () => {",
    "    paused = !paused;",
    "    frame.contentWindow.postMessage({ ponyglyph: paused ? 'pause' : 'play' }, '*');",
    "    button.textContent = paused ? 'Play background' : 'Pause background';",
    "  });",
    "})();",
    "<\/script>",
    "<!-- Set position:relative and z-index:1 on the hero content wrapper. -->"
  ].join("\n");
}

function addTextPreview(content) {
  const area = node("textarea", "code-preview");
  area.setAttribute("aria-label", tab === "agent" ? "Agent prompt" : "HTML embed code");
  area.readOnly = true;
  area.value = content;
  area.addEventListener("focus", () => area.select());
  pane.append(area);
}

function downloadLink(scene) {
  const link = node("a", "button primary", "Download ZIP");
  link.href = asset(scene, "background.zip");
  link.download = "ponyglyph-" + scene.id + ".zip";
  return link;
}

function validLovable(raw) {
  const url = new URL(raw);
  if (url.origin !== "https://lovable.dev" || !/^\/projects\/[a-zA-Z0-9-]+\/?$/.test(url.pathname)) {
    throw new Error("Enter a Lovable project URL, like https://lovable.dev/projects/your-project-id.");
  }
  return new URL(url.pathname, url.origin);
}

function renderDelivery() {
  const scene = exporting;
  const isPublic = scene.public || published.get(scene.id);
  pane.replaceChildren();
  for (const button of dialog.querySelectorAll("[data-tab]")) {
    button.setAttribute("aria-pressed", String(button.dataset.tab === tab));
  }
  if (tab === "download") {
    pane.append(node("p", "pane-copy", "Save the silent MP4, poster, and setup instructions. You can attach this ZIP to your agent or host the files with your site."));
    const actions = node("div", "dialog-actions");
    actions.append(downloadLink(scene));
    pane.append(actions);
    return;
  }
  if (!isPublic) {
    pane.append(node("p", "pane-copy", "Anyone with the link can view and download this version. Your original prompt stays private."));
    const actions = node("div", "dialog-actions");
    const publish = action(pendingCopy ? "Share and copy" : "Create share link", async () => {
      const opening = deliveryRevision;
      publish.disabled = true;
      try {
        await api("/api/publish", { id: scene.id, key: scene.key });
        published.set(scene.id, true);
        if (opening === deliveryRevision && dialog.open) {
          const request = pendingCopy;
          pendingCopy = null;
          renderDelivery();
          if (request) {
            await copy(request.agent ? promptFor(scene) : codeFor(scene));
            showStatus(dialogStatus, request.agent ? "Prompt copied for " + request.agent + "." : "HTML embed copied.");
          }
        }
      } finally {
        publish.disabled = false;
      }
    }, true);
    actions.append(publish, downloadLink(scene));
    pane.append(actions);
    return;
  }
  const actions = node("div", "dialog-actions");
  if (tab === "embed") {
    pane.append(node("p", "pane-copy", "Paste inside a hero or section that accepts custom HTML."));
    addTextPreview(codeFor(scene));
    actions.append(action("Copy HTML embed", async () => {
      await copy(codeFor(scene));
      showStatus(dialogStatus, "HTML embed copied.");
    }, true));
    pane.append(actions);
  } else {
    const text = promptFor(scene);
    pane.append(node("p", "pane-copy", "Copy the installation prompt, then paste it into the Codex or Claude Code chat for your website."));
    for (const agent of ["Codex", "Claude Code"]) {
      actions.append(action("Copy for " + agent, async () => {
        await copy(text);
        showStatus(dialogStatus, "Prompt copied. Paste it into " + agent + " with your site project open.");
      }, true));
    }
    pane.append(actions);
    addTextPreview(text);
    const more = node("details", "more-agents");
    more.append(node("summary", "", "Other agents"));
    const alternatives = node("div", "dialog-actions");
    alternatives.append(action("Copy agent prompt", async () => {
      await copy(text);
      showStatus(dialogStatus, "Agent prompt copied.");
    }));
    const vscode = node("a", "button", "Open in VS Code");
    vscode.href = "vscode://agents/new?prompt=" + encodeURIComponent(text);
    vscode.addEventListener("click", () => showStatus(dialogStatus, "If VS Code doesn’t open or already has a draft, copy the prompt above."));
    alternatives.append(vscode);
    if (settings.cursor) {
      const cursor = node("a", "button", "Open in Cursor");
      cursor.href = "https://cursor.com/link/prompt?text=" + encodeURIComponent(text);
      cursor.target = "_blank";
      cursor.rel = "noopener noreferrer";
      alternatives.append(cursor);
    }
    more.append(alternatives);
    const lovable = node("form", "lovable");
    const label = node("label", "", "Lovable project URL");
    label.htmlFor = "lovable-url";
    const input = node("input");
    input.id = "lovable-url";
    input.type = "url";
    input.required = true;
    input.placeholder = "https://lovable.dev/projects/…";
    const submit = node("button", "button", "Open in Lovable");
    submit.type = "submit";
    lovable.append(label, input, submit);
    lovable.addEventListener("submit", (event) => {
      event.preventDefault();
      try {
        const url = validLovable(input.value.trim());
        url.searchParams.set("prompt", text);
        window.open(url.href, "_blank", "noopener,noreferrer");
        showStatus(dialogStatus, "Check your Lovable project for the draft prompt.");
      } catch {
        showStatus(dialogStatus, "Enter a valid Lovable project URL.", true);
      }
    });
    more.append(lovable);
    pane.append(more);
  }
  if (!settings.publicOrigin && ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) {
    pane.append(node("p", "pane-copy", "This is a local preview. For remote sites or cloud agents, deploy the studio or attach the ZIP."));
  }
}

function openDelivery(scene, initialTab = "agent", copyRequest = null) {
  if (!scene) return;
  exporting = scene;
  deliveryRevision += 1;
  tab = initialTab;
  pendingCopy = copyRequest;
  find("delivery-scene").textContent = scene.title;
  showStatus(dialogStatus, "");
  renderDelivery();
  dialog.showModal();
}

async function quickCopy(agent) {
  const scene = current;
  if (!scene) return;
  const destination = agent ? "agent" : "embed";
  if (!scene.public && !published.has(scene.id)) {
    openDelivery(scene, destination, {agent});
    return;
  }
  try {
    await copy(agent ? promptFor(scene) : codeFor(scene));
    let message = agent ? "Prompt copied. Paste into " + agent + " in your site project." : "Embed copied. Paste inside your hero.";
    if (!settings.publicOrigin && ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) {
      message += agent ? " For a cloud agent, attach the ZIP from More exports." : " This preview URL works locally. Deploy the studio for a public embed.";
    }
    showStatus(find("quick-status"), message);
  } catch {
    openDelivery(scene, destination);
    showStatus(dialogStatus, "Select the text and copy it.");
  }
}
find("quick-embed").addEventListener("click", () => quickCopy());
document.querySelectorAll("[data-agent]").forEach(button =>
  button.addEventListener("click", () => quickCopy(button.dataset.agent)));

find("add-current").addEventListener("click", () => openDelivery(current));
find("close-dialog").addEventListener("click", () => dialog.close());
dialog.querySelectorAll("[data-tab]").forEach((button) => {
  button.addEventListener("click", () => {
    pendingCopy = null;
    tab = button.dataset.tab;
    showStatus(dialogStatus, "");
    renderDelivery();
  });
});

try {
  ({ scenes, ...settings } = await api("/api/scenes"));
  const landscapeScenes = scenes.filter(scene => scene.collection !== "dark");
  railSceneCount = landscapeScenes.length;
  cards.replaceChildren(...landscapeScenes.map(scene => makeCard(scene)), ...landscapeScenes.map(scene => makeCard(scene, true)));
  darkCards.replaceChildren(...scenes.filter(scene => scene.collection === "dark").map(scene => makeCard(scene, false, true)));
  showScene(scenes[0]);
  setBase(scenes[0]);
  if (checkoutSession) {
    sessionStorage.setItem("ponyglyph-checkout", checkoutSession);
    history.replaceState(null, "", location.pathname + "#compose");
    const draft = JSON.parse(sessionStorage.getItem("ponyglyph-draft") || "null");
    if (draft?.base) showScene(draft.base);
    setBase(draft?.base ?? null);
    promptField.value = draft?.prompt || "";
    updateCounter();
    renderMode.value = "ai";
    find("compose").scrollIntoView();
  }
  syncRenderMode();
} catch (error) {
  find("scene-description").textContent = "The studio could not load. Refresh to try again.";
  find("add-current").disabled = find("customize").disabled = true;
}

