<div align="center">

# ✳ Ponyglyph

**Animated ASCII landscapes for website heroes**

[Explore the scenes](#the-collection) · [Run the studio](#run-the-studio) · [Add a scene to your site](#add-a-scene-to-your-site)

<img src="docs/northern-lights.gif" width="900" alt="Mint and lavender ASCII curtains moving above a mountain fjord and its rippling reflection">

*The Northern Lights loop, rendered by Ponyglyph.*

</div>

## The collection

| Northern lights | Starry night | The rainy bookshop |
|:---:|:---:|:---:|
| ![Aurora above a fjord](samples/aurora-fjord-glyphs/thumb.jpg) | ![Moon over a hillside village](samples/starry-village-glyphs/thumb.jpg) | ![A bookshop window on a rainy lane](samples/rainy-bookshop-glyphs/thumb.jpg) |
| **The lakeside swing** | **The harbour tram** | **Shelter in the pines** |
| ![An amber maple above the lake](samples/lakeside-maple-fine-glyphs/thumb.jpg) | ![A red tram crossing stone arches](samples/city-tram-fine-glyphs/thumb.jpg) | ![A cabin in a snowy forest](samples/forest-cabin-fine-glyphs/thumb.jpg) |

Scroll over the pinned landscape to browse the scene galleries. Select a scene to fill the page, or keep scrolling to its prompt editor. Try **“Add soft snowfall”** or **“Redraw this with binary glyphs.”** Each edit produces a new preview and its own downloadable assets.

### How the characters move

The local renderer samples a painting onto a **480 × 270 character grid**. The aurora is synthesized from bands of upright and diagonal glyphs. As the crest travels, it writes characters into new cells and clears the old ones. Water, rain and snow follow separate paths, clipped to the relevant parts of the landscape. FFmpeg encodes the result at **2400 × 1350**, with the same silent loop used for preview and export.

The studio has keyboard navigation, an animation pause control, reduced-motion support, and an optional original piano soundtrack.

## Run the studio

Install Python 3.11+ and FFmpeg with H.264 support. From the repository root:

```sh
python -m pip install -r requirements.txt
python server.py
```

Open **[the local studio](http://127.0.0.1:8765/)**. Windows users can also launch **Start Ponyglyph.cmd**. If FFmpeg is outside your PATH, set `FFMPEG_PATH` to its executable.

The six built-in scenes and local edits work without an API key. To generate new subjects from arbitrary prompts, configure paid AI generation below. That path generates reference frames and an anchored video, then converts the footage to ASCII. Usage is billed to the configured Runway account.

## Dark Fantasy

The Dark Fantasy collection includes The Eclipse Abbey, The Drowned Shrine, The Ash Dragon's Grave, and The Moonfall Observatory. The original Gothic landscapes feature moving ASCII embers and wisps, with a dedicated soundtrack of low strings and distant bells. The score switches with the selected scene when sound is on.

## Paid AI generation

Free atmospheric edits use the local renderer. Paid AI generation uses one verified Stripe Checkout Session per render. Keep the payment and Runway credentials server-side.

- Create a **one-time** Stripe Payment Link for one render and choose its price. Use immediate payment methods, and set its completion redirect to `https://YOUR-STUDIO/?checkout={CHECKOUT_SESSION_ID}`.
- Set `PONYGLYPH_CHECKOUT_URL`, `PONYGLYPH_STRIPE_PAYMENT_LINK_ID`, `STRIPE_SECRET_KEY`, and `RUNWAYML_API_SECRET`.
- Use persistent `PONYGLYPH_DATA` for purchased outputs and checkout redemption records. Run one service instance. Test in Stripe test mode before enabling live payments.
- The app verifies the paid session and its Payment Link with Stripe before starting Runway. A failed render releases its receipt for another attempt in the same browser. An interrupted service process can require manual reconciliation.

## Add a scene to your site

| From the hero | What you receive |
|---|---|
| **Codex / Claude Code** | A ready-to-paste prompt with the selected snapshot, asset links and integration instructions for your project chat. |
| **Copy embed** | A sandboxed player and positioning code for placing the loop behind an existing section. |
| **More exports → Download** | A ZIP containing the silent MP4, poster and setup notes. Serve the files locally or attach the ZIP to your coding agent. |

Edits are private until you create a share link. Anyone with that link can access the version. Earlier links keep their original artwork. The shared snapshot omits the original generation prompt.

## Visit analytics

To use [PostHog](https://posthog.com/docs/getting-started/install), set `PONYGLYPH_POSTHOG_PROJECT_TOKEN` to the public project token (starting with `phc_`) and `PONYGLYPH_POSTHOG_REGION` to `us` (default) or `eu` in Render. The homepage reports one anonymous `$pageview` directly from the browser. PostHog can count total pageviews and unique anonymous browser IDs. The integration uses local storage for that ID and excludes URLs' query strings and fragments. Checkout pages, shared backgrounds, embeds, and API requests are excluded. Metrics begin after setup.

[Cloudflare Web Analytics](https://developers.cloudflare.com/web-analytics/get-started/) remains available through `PONYGLYPH_CLOUDFLARE_ANALYTICS_TOKEN` when PostHog is unset.

## Soundtrack

Set `PONYGLYPH_SOUNDTRACK_URL` to a direct HTTPS audio URL you have permission to use. The studio loops that track across all scenes and attempts to start sound on arrival. When the browser blocks autoplay, visitors can start it from the speaker button. Turning sound off is remembered in that browser. Without a configured URL, the original scene scores remain available from the speaker button.

## Hosting and verification

Run a single Python server behind HTTPS with persistent storage. A Dockerfile is included.

| Setting | Purpose |
|---|---|
| `PONYGLYPH_PUBLIC_ORIGIN` | Public HTTPS origin used in agent handoffs and embeds. A localhost URL is only reachable from the same machine. |
| `PONYGLYPH_DATA` | Persistent storage for generated versions and their sharing state. |
| `PONYGLYPH_HOST`, `PORT` | Server bind address and port. The container listens on all interfaces. |

Existing deployments can continue to use their previous environment variable names. Update scripts to use the Ponyglyph names above.

Configure request and spending limits at your hosting edge before opening paid generation to visitors. The in-memory queue limits concurrent jobs. If a parent site restricts embedded content, allow the studio origin in its frame policy or use the downloadable assets.

```sh
python -m unittest discover -s tests -v
```

Tests cover preview/export consistency, private downloads, immutable revisions, failure handling and an open-ended generation workflow using a local provider fixture.
