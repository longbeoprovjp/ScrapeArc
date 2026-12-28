# ScrapeArc

[![tests](https://github.com/longbeoprovjp/ScrapeArc/actions/workflows/tests.yml/badge.svg)](https://github.com/longbeoprovjp/ScrapeArc/actions/workflows/tests.yml)
[![release](https://github.com/longbeoprovjp/ScrapeArc/actions/workflows/release.yml/badge.svg)](https://github.com/longbeoprovjp/ScrapeArc/pkgs/container/scrapearc)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A self-hosted photo and video archive with a scraper built in. Point it at a website's listing page, choose
keywords, and it saves matching posts with their pictures, titles, upload dates and tags into a private, searchable
gallery that you open from any device on your network.

One Docker container, one data folder, no database server.

**Who it's for:** people who follow pictures and videos on a few sites and want their own private, searchable copy
of the ones they care about, on their own computer, without running a database server or writing site-specific code.

<p align="center"><img src="docs/screenshots/demo.gif" width="88%" alt="Searching with tag suggestions, opening a post, going back to the list, favorites and stats"></p>

<p align="center">
  <img src="docs/screenshots/gallery.jpg" width="66%" alt="The gallery">
  <img src="docs/screenshots/phone.jpg" width="22%" alt="The gallery on a phone">
</p>

## What it does

- **Gallery with tags.** Search with `tag1 tag2 -excluded type:video title:word res:1080p`. Filter by favorites, pictures,
  videos or possible duplicates, sort by the date on the original site or by file size, and save the searches you use a
  lot in the sidebar.
- **Your own tag types.** Decide what kinds of tags you keep (person, artist, place, …), each with its own colour and
  section. Scraped tags can be typed automatically by their position on the site.
- **Scraper that works on many sites.** No site is built in: it finds posts, titles, tags and media on its own, with
  CSS selectors as a fallback. Run it once, start from any page, stop at a date or a count, or let it rescan on a
  timer. You can also save a single post from its URL.
- **New posts.** One list with what your scrapes saved and you haven't seen yet (scrolled past or opened, you choose), and a bell that says when there is
  more and which scrape it came from.
- **A clean-up crew.** Untagged posts one at a time (type, Enter, next), look-alike pictures side by side with one key to
  keep the better copy, and tags or whole posts changed, merged or deleted many at once.
- **Nothing is gone by accident.** Deleted posts wait in a Bin for 30 days with their pictures and tags. The app warns
  when the disk is nearly full, or when an auto rescan keeps failing.
- **"Save to …" bookmark or toolbar button** for sites where you need to be logged in. Your own browser downloads
  the post, so the app never sees your password and nothing crawls the site.
- **No duplicate pictures.** If a post has resized copies of the same picture, only the largest is kept, but two shots
  that differ slightly (someone blinks) are both kept. Files you delete are never downloaded again.
- **Yours to customize.** Pick the app's name and icon the first time you open it, set separate desktop and phone
  backgrounds (with cropping), and change the colors. Name, icon and backgrounds are shared by all your devices.
- **Made for phones too.** Add it to your Home Screen to use it full screen like an app. It reopens on the post you
  were looking at.
- **Private by default.** It has a password login and stays on your own network. Add Tailscale for HTTPS from anywhere.

## Quick start

You need Docker with the Compose plugin. The ready-made image runs on regular PCs (amd64) and ARM boards such as a
Raspberry Pi 4/5 (arm64).

```
mkdir scrapearc && cd scrapearc && mkdir data
curl -O https://raw.githubusercontent.com/longbeoprovjp/ScrapeArc/main/docker-compose.yml
docker compose up -d
```

Open `http://<this-machine>:8090`. The first visit asks you to **choose your password**, a name and an icon.
Update later with `docker compose pull && docker compose up -d`.

To build from the source code instead, see [Installing with Docker](docs/install.md). Without Docker (for
development): `python -m venv .venv && .venv/bin/pip install -r requirements-mini.txt && make dev`.

## How it compares

| | ScrapeArc | gallery-dl | Hydrus Network | szurubooru | Immich / PhotoPrism |
|---|---|---|---|---|---|
| What it is | Web gallery + scraper | Command-line downloader | Desktop media manager | Web image board | Personal photo library |
| Downloads from sites | Yes, any listing page (no per-site code) | Yes, per-site extractors | Yes, per-site downloaders | No | No (phone backup) |
| Sites that need a login | Bookmark / toolbar button in your own browser | Cookies or passwords in its config | Cookies | n/a | n/a |
| Browse and search | Web app, phones included | No (files on disk) | Desktop app | Web app | Web and phone apps |
| What it needs | One container, SQLite | Python | Desktop PC | Several containers + PostgreSQL | A server with a database |

They're all good at what they do. ScrapeArc is for when you want the downloading and the browsing in one small
self-hosted app.

## Guides

| Guide | What it covers |
|---|---|
| [Installing with Docker](docs/install.md) | Full setup on Debian or Ubuntu, updates, backups, Proxmox LXC, troubleshooting |
| [Using the app](docs/usage.md) | Gallery, search, posts, tags, uploads, customizing |
| [Scraping](docs/scraping.md) | Run once, auto rescan, single posts, start page, selectors |
| [The "Save to …" bookmark](docs/bookmark.md) | Saving posts from sites that need a login |
| [HTTPS and access from anywhere](docs/remote-access.md) | Tailscale setup |
| [Encrypted data drive](docs/encrypted-drive.md) | Optional: keep the archive on a LUKS-encrypted disk, unlocked at boot by the TPM chip |
| [Security](docs/security.md) | What is protected and how, and what you should do |
| [Development](minibooru/README.md) | Code layout, tests, adding import sources |

## Use it responsibly

This tool downloads content from websites. You are responsible for how you use it:

- **Follow each site's terms of service.** Many sites forbid automated downloading. If a site says no, don't scrape it.
- **Respect copyright.** Pictures and videos belong to their creators. Keep your archive for personal use; don't
  re-upload, sell or redistribute what you collect.
- **Be gentle with servers.** The scraper obeys `robots.txt`, waits between requests (2 seconds by default) and backs
  off when a site is struggling. Don't lower those limits or run many scrapers against the same site at once.
- **Don't collect private information about people**, and don't use it to get around paywalls or access controls.
  The bookmark only saves what your own account can already see.

The authors don't endorse any particular site and aren't responsible for how the software is used.

## Credits

- Built with FastAPI, SQLite, Pillow, httpx and Beautiful Soup.
- The tour uses [driver.js](https://github.com/kamranahmedse/driver.js) (MIT), bundled in `minibooru/static/vendor`.

## License

[MIT](LICENSE) for the code.
