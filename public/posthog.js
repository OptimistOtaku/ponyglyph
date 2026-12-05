(() => {
  if (navigator.globalPrivacyControl || navigator.doNotTrack === "1" || navigator.webdriver) return;

  const { token, region } = document.currentScript.dataset;
  const storageKey = "ponyglyph.analytics.visitor";
  let visitor = crypto.randomUUID();
  try {
    visitor = localStorage.getItem(storageKey) || visitor;
    localStorage.setItem(storageKey, visitor);
  } catch {
    // Browsers that block local storage can still report a page view.
  }

  const properties = {
    $current_url: location.origin + location.pathname,
    $host: location.host,
    $pathname: location.pathname,
    $process_person_profile: false,
  };
  if (document.referrer) {
    const referrer = new URL(document.referrer);
    properties.$referrer = referrer.origin;
    properties.$referring_domain = referrer.hostname;
  }

  fetch(`https://${region}.i.posthog.com/i/v0/e/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ api_key: token, event: "$pageview", distinct_id: visitor, properties }),
    credentials: "omit",
    referrerPolicy: "no-referrer",
    keepalive: true,
  }).catch(() => {});
})();
