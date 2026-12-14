# Astra Gallery

An unofficial gallery of public X posts made with GPT-6.3 Astra: games, motion pieces, ads, 3D worlds and video analysis, with the prompt whenever the author shared it.

- Videos play straight from X's video servers; each card links to the original post.
- Light and dark themes follow the system setting and remember your choice.
- Everything is in one file, `index.html`, so it also works when opened from disk.

Videos and prompts belong to their authors. Data as of December 13, 2026 (528 posts).

## Updates

A GitHub Actions workflow (`.github/workflows/update.yml`) runs every 6 hours. It reads the source gallery's public data, adds new posts to `data/items.json`, makes small preview clips and poster frames under `media/`, rebuilds `index.html` from `template.html`, and commits the result.
