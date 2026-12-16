# Brand

| File | Use |
|---|---|
| `icon.svg`, `icon.png` | The icon: favicons, avatars, app and tab icons, chat emoji. Readable down to 16 px. The PNG is 512 × 512. |
| `logo.svg`, `logo.png` | Icon and wordmark, for light backgrounds. |
| `social-preview.svg`, `social-preview.png` | 1280 × 640 card for the repository's GitHub social preview and for link previews elsewhere. |

The SVGs are the sources; the PNGs are renders of them.

The icon follows the uBix family tile (uBixSys blue `#0f62fe`, white shapes at full and
55% opacity). A collie in profile with a page in its mouth: it fetches the one you asked for.
It is drawn side on, with a folded ear tip, a long muzzle and a ruff, so it never reads as
uBixKelpie's front-on head at small sizes.

The wordmark is IBM Plex Sans, `uBix` light and `Collie` semibold. In SVG it is live text that
falls back to Helvetica Neue or Arial where Plex is not installed.

The social card's diagram: four documents, and one passage fetched out of one of them,
carrying its citation.

## Regenerating the PNGs

After editing an SVG:

```sh
rsvg-convert -w 512 -h 512 docs/brand/icon.svg -o docs/brand/icon.png
rsvg-convert -h 160 docs/brand/logo.svg -o docs/brand/logo.png
rsvg-convert -w 1280 -h 640 docs/brand/social-preview.svg -o docs/brand/social-preview.png
```

Render with IBM Plex Sans (weights 300, 400 and 600: the social card's tagline is regular)
for the exact face. The PNGs here were
rendered with it. On macOS, if Plex is not installed system-wide, point fontconfig at the
TTFs and set `PANGOCAIRO_BACKEND=fc` so `rsvg-convert` uses them.

## GitHub social preview

GitHub has no API for this setting, so a person uploads `social-preview.png` by hand:
Settings → General → Social preview → Upload an image.

## Use of the brand

These files are in use by the project and are not covered by the code license. See
[TRADEMARKS.md](../../TRADEMARKS.md).
