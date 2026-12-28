# Changelog

## Unreleased

- **New posts**: one list with what your scrapes saved and you haven't seen yet, in the sidebar, in the buttons on phones
  and at the top of the bell. A dot marks new posts in every list. Choose what counts as seen: scrolling past a post, or
  only opening it.
- **Auto rescans catch up**: one that reached its post limit, was stopped, or lost the connection goes back for the posts it
  didn't get to (for up to a week). Before, those posts were never saved.
- **Big galleries are saved whole**: up to 200 files per post (it was 40, without a word).
- Fixed: pictures shown only as a small preview linking to the full size were left out; relative links broke after a
  redirect; an old pinned post shown twice could end a scrape by date; stopping a rescan hid its failure warning. A
  redirect to a page that robots.txt forbids is no longer followed.
- **Duplicate clean-up looks at colours too**: two versions of one drawing that differ only in colour are never treated as
  copies, and a post whose file is missing is never kept over a good one. Merging posts keeps their look-alike pairs.
- Fixed: a blocked tag could come back through another tag that implies it; `title:` searches treat `_` and `%` literally.
- **Easier to read**: tag chips, tag types and red buttons have enough contrast in light and dark, whatever colour a
  type has. Long tags wrap or end in "…" instead of running off a phone's screen.
- **Times in your own time zone** on posts, the Bin, Stats and the bookmark page (they were shown in UTC).
- **Phones**: the filters and "posts per row" take one row less above the pictures, and touch targets are bigger.
- **A page that doesn't exist** says so and links to the gallery and the Bin, also for mistyped addresses.
- Fixed: on the Scrape page, switching to "a single post" and back left the stop and auto rescan fields switched off.
- Fixed: pictures that could be lost when duplicates were cleaned up, copies cut off by a failed download, and Prev/Next
  leaving the list you came from. Animated pictures stay animated.

## 1.5.0 (2026-12-24)

- **Sign in with Tailscale** (optional): when the app is reachable only through `tailscale serve`, the logins in
  `MINIBOORU_TAILSCALE_USERS` count as signed in, so your own devices skip the password page. See
  [HTTPS and access from anywhere](docs/remote-access.md#optional-sign-in-with-tailscale).

## 1.4.0 (2026-12-20)

- **A bell for new posts**: it counts the posts your scrapes saved since you last opened it, and lists the scrapes they
  came from. Click one to see just those posts.
- **Phones**: while you select posts, the buttons (Edit tags, Merge, Delete) stay in a bar at the bottom of the screen.

## 1.3.0 (2026-12-19)

- **A sidebar on computers**: filters, saved searches and every page in one list on the left, which can shrink to
  icons. Everything above the pictures now fits on one row. Phones keep their layout.
- **A quick tour**: new visitors are offered a one-minute tour once per browser. Start it any time with **Take the
  tour** in the menu. An empty archive now shows the ways to add the first posts.
- **Saved searches**: give a search a name and it's one click away in the sidebar, on all your computers.

## 1.2.0 (2026-12-19)

- **Choose your password on the first visit**: a new install asks for it on the welcome page (with the name
  and icon), stored as a salted hash; change it later under Customize → 🔑 Password. `MINIBOORU_PASSWORD` in the
  settings file is now optional and still wins when set. The quick-start compose file needs no editing.
  **Already installed?** Nothing to do: your `MINIBOORU_PASSWORD` keeps working. Remove it and restart to choose a
  password in the app instead.
- For developers: `core.py` became the `minibooru/core/` package, one module per topic (tags, files, Bin,
  duplicates, branding, search...); `core.<name>` works as before.

## 1.1.0 (2026-12-10)

- **Resolution filter**: `res:480p` … `res:8k` in the search, or the dropdown next to the sort (also on tag
  pages), and **sorting by file size** (biggest or smallest first). File sizes are noted once per file in the
  background after an update.
- For developers: the pages moved out of `web.create_app` into `minibooru/routes/`, one module per topic.
- **Tag one by one**: untagged posts one at a time; Enter saves and shows the next, with tag suggestions, same tags
  as last time (↑) and recently used tags.
- **Failing auto rescans are reported**: after 3 failed runs in a row over a day (site down, or nothing found on the
  page because its layout changed), the gallery and the Scrape page say so.
- **Bin**: deleted posts (also from duplicate review and Clear all) can be restored for 30 days, with their pictures,
  tags and scrape records; a daily clean-up removes older ones. The Stats page shows what the Bin holds.
- **Low-space warning** on the gallery and the Stats page when less than 15 GB is free.
- **Needs tags** filter: posts with no tag besides upload.
- **Sure duplicates** also clears a single picture that is already one of the pictures of a post with several files
  (that post is kept whole).
- Tags page: explanations and lists in boxes, like the Scrape and Stats pages.
- **Duplicate review** lists every picture of both posts; click one to see it big. It opens on the two closest
  pictures, so a single picture's match inside a post with several files is in front of you.
- The image now uses Python 3.15 (was 3.12) and FastAPI 0.163.1; build tooling updated.
- **Send from the iPhone's Photos app**: a page linked from the upload window sets up an Apple Shortcut in the share
  sheet. It uses a private upload key (only allows adding files; make a new one any time) instead of the login.
- iPhone **HEIC photos become JPEG** on upload, so every browser can show them.
- **Select posts → Edit tags**: add and/or remove tags on all selected posts at once, with suggestions while typing.
- **Locked-drive safety**: with `MINIBOORU_DATA_REQUIRED=1` the app won't start a new, empty archive in a data
  folder whose encrypted drive isn't unlocked yet; it shows a "data is locked" page instead.
- Docs: unlocking the encrypted drive with the TPM chip.
- **Sure duplicates**: clear near-certain look-alike pairs at once (single pictures, same shape, almost identical)
  after looking at a sample; the bigger picture is kept. Videos, multi-file posts and less certain pairs stay for review.
- Resolving a duplicate keeps the copy's scrape record and remembers its file, so a rescan doesn't save it again, and the
  **upload** tag no longer moves onto a post that wasn't uploaded (also for Select posts → Merge into one).

## 1.0.0

The first release.

- **Gallery** with tag search (`tag -tag type:video title:word`; words that aren't tags search titles), filter
  buttons, sorting by the date posted on the original site, posts per row, and multi-file posts.
- **Scraper** that works on many sites without site-specific code: keywords, start page, stop at a count or a date,
  auto rescans on a timer, single posts. Obeys robots.txt and waits between requests. A run cut off by a restart
  continues from the page it reached.
- **"Save to …" bookmark and toolbar button** for sites that need a login: your own browser downloads the post.
- **Duplicates**: copies of the same picture inside a post are dropped, look-alike posts are flagged, and a review page
  goes through them one pair at a time.
- **Tags**: your own tag types and colours, aliases, implications, blocked tags, tag suggestions while typing.
- **Phones**: one-row header, add to Home Screen (opens where you left off), separate phone background and layout.
- **Customize**: name, icon, backgrounds, ready-made colour setups that pass WCAG contrast checks, every box's colour.
- **Stats**: totals, storage and free space, posts per month, top tags.
- Ready-made Docker image for amd64 and arm64.
