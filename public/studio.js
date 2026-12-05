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
const { scenes, ...settings } = JSON.parse(find("studio-data").textContent);
const examples = [...cards.children, ...darkCards.children];
let current;
let base;
let exporting;
let tab = "agent";
let revision = 0;
let deliveryRevision = 0;
let pendingAgent = null;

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

async function revealOpeningStill(poster) {
  if (motion.matches) return;
  const source = poster.src;
  try {
    await poster.decode();
  } catch {
    return;
  }
  if (motion.matches || source !== poster.src || document.hidden) return;

  const canvas = find("arrival-static");
  const context = canvas.getContext("2d");
  if (!context) return;
  const { clientWidth: width, clientHeight: height } = find("scene");
  const cell = Math.max(10, Math.ceil(Math.sqrt(width * height / 4800)));
  canvas.width = width;
  canvas.height = height;
  context.font = `${cell}px monospace`;
  context.textBaseline = "top";
  const ink = document.body.classList.contains("dark-scene") ? "#e9b8a2" : "#c9eee5";
  const glyphs = " .:;+=~*01%#";
  const start = performance.now();
  let previousFrame = -1;
  function draw(time) {
    const progress = Math.max(0, (time - start) / 450);
    if (progress >= 1 || motion.matches || source !== poster.src || document.hidden) {
      canvas.hidden = true;
      return;
    }
    const frame = Math.floor(progress * 7);
    if (frame !== previousFrame) {
      previousFrame = frame;
      context.clearRect(0, 0, width, height);
      context.fillStyle = "#101619";
      context.globalAlpha = .43;
      context.fillRect(0, 0, width, height);
      context.fillStyle = ink;
      context.globalAlpha = .4;
      for (let y = 0; y < height; y += cell) {
        for (let x = 0; x < width; x += cell) {
          if (Math.random() < .38) context.fillText(glyphs[Math.floor(Math.random() * glyphs.length)], x, y);
        }
      }
    }
    canvas.style.opacity = (1 - progress) ** 2;
    canvas.hidden = false;
    requestAnimationFrame(draw);
  }
  draw(start);
}

function playControl(video, button) {
  let visible = false;
  let intent = false;
  let source;
  let frame;
  const update = () => {
    button.setAttribute("aria-label", video.paused ? "Play animation" : "Pause animation");
    button.querySelector("use").setAttribute("href", video.paused ? "#i-play" : "#i-pause");
  };
  const sync = () => {
    if (source && intent && visible && !document.hidden) {
      if (video.getAttribute("src") !== source) video.src = source;
      video.play().catch(update);
    } else {
      video.pause();
    }
    update();
  };
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }, { threshold: .12 }).observe(video);
  document.addEventListener("visibilitychange", sync);
  motion.addEventListener("change", () => {
    if (!motion.matches) return;
    intent = false;
    video.classList.remove("ready");
    sync();
  });
  button.addEventListener("click", () => { intent = !intent; sync(); });
  video.addEventListener("loadeddata", sync);
  video.addEventListener("playing", () => {
    const reveal = () => { video.classList.add("ready"); update(); };
    if (video.requestVideoFrameCallback && !video.classList.contains("ready")) {
      if (frame !== undefined) video.cancelVideoFrameCallback(frame);
      frame = video.requestVideoFrameCallback(() => { frame = undefined; reveal(); });
    } else {
      reveal();
    }
  });
  video.addEventListener("pause", update);
  video.addEventListener("error", () => { video.classList.remove("ready"); update(); });
  return (url) => {
    if (frame !== undefined) {
      video.cancelVideoFrameCallback(frame);
      frame = undefined;
    }
    video.classList.remove("ready");
    source = url;
    if (video.hasAttribute("src")) {
      video.removeAttribute("src");
      video.load();
    }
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
  document.body.classList.toggle("dark-scene", scene.collection === "dark");
  document.body.style.setProperty("--crop", scene.crop + "%");
  find("scene").dataset.active = scene.id;
  const poster = find("poster");
  const still = asset(scene, position < 0 ? "poster.jpg" : "hero.webp");
  if (poster.getAttribute("src") !== still) poster.src = still;
  setDownload(find("quick-download"), scene);
  previewVideo(asset(scene, "loop.mp4"));
  find("sample-kicker").textContent = scene.kicker;
  const heading = find("sample-heading");
  heading.replaceChildren();
  scene.heading.split("|").forEach((line, index) => {
    if (index) heading.append(document.createElement("br"));
    heading.append(document.createTextNode(line));
  });
  syncSoundtrack(scene);
  for (const example of examples) {
    example.setAttribute("aria-pressed", String(scene.id === example.dataset.scene));
  }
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

const scenesById = new Map(scenes.map(scene => [scene.id, scene]));
const firstDarkScene = scenes.find(scene => scene.collection === "dark");
for (const example of examples) {
  example.addEventListener("click", () => selectExample(scenesById.get(example.dataset.scene)));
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

document.querySelectorAll('a[href="#dark-fantasy"]').forEach(link => {
  link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (firstDarkScene && current?.collection !== "dark") selectExample(firstDarkScene);
  });
});

find("customize").addEventListener("click", () => {
  promptField.focus({preventScroll:true});
  find("compose").scrollIntoView({behavior: motion.matches ? "instant" : "smooth"});
});

for (const link of document.querySelectorAll(".collection-preview")) {
  link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (location.hash !== link.hash) history.pushState(null, "", link.hash);
    find("scene-label").focus({preventScroll: true});
    find("exhibit").scrollIntoView({behavior: motion.matches ? "instant" : "smooth"});
  });
}

const score = find("score");
const musicButton = find("music");
const muteKey = "ponyglyph.music-off";
let musicEnabled = !musicIsOff();
score.volume = .38;
function syncSoundtrack(scene) {
  const track = scene.collection === "dark" ? settings.soundtrackUrl || "/dark-fantasy.mp3" : "/meadow.mp3";
  const changed = score.getAttribute("src") !== track;
  if (changed) score.src = track;
  if (musicEnabled && (changed || score.paused)) playMusic();
}
function syncMusic() {
  musicButton.title = score.paused ? "Play background music" : "Turn off background music";
  musicButton.setAttribute("aria-pressed", String(!score.paused));
}
function musicIsOff() {
  try {
    return localStorage.getItem(muteKey) === "1";
  } catch {
    return false;
  }
}
function retryMusic(event) {
  if (musicEnabled && score.paused && !musicButton.contains(event.target)) playMusic();
}
function playMusic() {
  score.play().catch(error => {
    syncMusic();
    if (musicEnabled && error.name === "NotAllowedError") {
      document.addEventListener("click", retryMusic, {once:true});
    }
  });
}
musicButton.addEventListener("click", () => {
  musicEnabled = score.paused;
  try {
    localStorage.setItem(muteKey, musicEnabled ? "0" : "1");
  } catch {
    // Sound controls also work with browser storage disabled.
  }
  if (musicEnabled) {
    playMusic();
  } else {
    document.removeEventListener("click", retryMusic);
    score.pause();
  }
});
score.addEventListener("play", syncMusic);
score.addEventListener("playing", syncMusic);
score.addEventListener("pause", syncMusic);
score.addEventListener("error", syncMusic);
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

function setDownload(link, scene) {
  link.href = asset(scene, "background.zip");
  link.download = "ponyglyph-" + scene.id + ".zip";
}

function downloadLink(scene) {
  const link = node("a", "button primary", "Download ZIP");
  setDownload(link, scene);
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
    const publish = action(pendingAgent ? "Share and copy" : "Create share link", async () => {
      const opening = deliveryRevision;
      publish.disabled = true;
      try {
        await api("/api/publish", { id: scene.id, key: scene.key });
        published.set(scene.id, true);
        if (opening === deliveryRevision && dialog.open) {
          const agent = pendingAgent;
          pendingAgent = null;
          renderDelivery();
          if (agent) {
            await copy(promptFor(scene));
            showStatus(dialogStatus, "Prompt copied. Paste into " + agent + " in your site project.");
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

function openDelivery(scene, initialTab, agent = null) {
  if (!scene) return;
  exporting = scene;
  deliveryRevision += 1;
  tab = initialTab;
  pendingAgent = agent;
  find("delivery-scene").textContent = scene.title;
  showStatus(dialogStatus, "");
  renderDelivery();
  dialog.showModal();
}

async function quickCopy(agent) {
  const scene = current;
  if (!scene) return;
  if (!scene.public && !published.has(scene.id)) {
    openDelivery(scene, "agent", agent);
    return;
  }
  try {
    await copy(promptFor(scene));
    let message = "Prompt copied. Paste into " + agent + " in your site project.";
    if (!settings.publicOrigin && ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) {
      message += " For a cloud agent, attach the ZIP from Download.";
    }
    showStatus(find("quick-status"), message);
  } catch {
    openDelivery(scene, "agent");
    showStatus(dialogStatus, "Select the text and copy it.");
  }
}
document.querySelectorAll("[data-agent]").forEach(button =>
  button.addEventListener("click", () => quickCopy(button.dataset.agent)));

find("add-current").addEventListener("click", () => openDelivery(current, "embed"));
find("close-dialog").addEventListener("click", () => dialog.close());
dialog.querySelectorAll("[data-tab]").forEach((button) => {
  button.addEventListener("click", () => {
    pendingAgent = null;
    tab = button.dataset.tab;
    showStatus(dialogStatus, "");
    renderDelivery();
  });
});

const openingScene = scenesById.get(find("scene").dataset.active);
showScene(openingScene);
setBase(openingScene);
if (checkoutSession) {
  try {
    sessionStorage.setItem("ponyglyph-checkout", checkoutSession);
    history.replaceState(null, "", location.pathname + "#compose");
    const draft = JSON.parse(sessionStorage.getItem("ponyglyph-draft") || "null");
    if (draft?.base) showScene(draft.base);
    setBase(draft?.base ?? null);
    promptField.value = draft?.prompt || "";
    updateCounter();
    renderMode.value = "ai";
    find("compose").scrollIntoView({behavior: "instant"});
  } catch {
    showStatus(status, "The saved checkout could not be restored. You can still browse and preview scenes.", true);
  }
}
syncRenderMode();
revealOpeningStill(find("poster"));

