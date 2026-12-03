const video = document.querySelector("video");
const motion = matchMedia("(prefers-reduced-motion: reduce)");
let inView = true;
let userPaused = false;

function syncPlayback() {
  if (motion.matches) {
    video.pause();
    video.classList.remove("ready");
    return;
  }
  if (userPaused || document.hidden || !inView) {
    video.pause();
    return;
  }
  if (!video.hasAttribute("src")) video.src = video.dataset.src;
  video.play().catch(() => video.classList.remove("ready"));
}

new IntersectionObserver(([entry]) => {
  inView = entry.isIntersecting;
  syncPlayback();
}).observe(video);
document.addEventListener("visibilitychange", syncPlayback);
motion.addEventListener("change", syncPlayback);
video.addEventListener("playing", () => video.classList.add("ready"));
video.addEventListener("error", () => video.classList.remove("ready"));
window.addEventListener("message", (event) => {
  if (event.source !== window.parent) return;
  const command = event.data?.ponyglyph ?? event.data?.glyphfield;
  if (command !== "pause" && command !== "play") return;
  userPaused = command === "pause";
  syncPlayback();
});
syncPlayback();

