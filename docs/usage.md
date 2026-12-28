# Using the app

[← Back to the README](../README.md)

![Gallery](screenshots/gallery.jpg)

## First visit

The first time, the app asks you to **choose your password** (unless `MINIBOORU_PASSWORD` is set in the settings
file; then log in with that one), a **name** (default
"ScrapeArc"), an optional **icon**, and optional **tag types** (see below). The name and icon show in the header
and the browser tab, and you can change them later in **Customize**. A new install starts with a plain dark blue
screen; add a background picture in Customize if you like.

## The quick tour

The first time you open the gallery in a browser, a small card offers a one-minute tour. Say **No thanks** and it won't
ask again in that browser. **Take the tour** in the menu starts it whenever you like.

![The tour](screenshots/tour.jpg)

## The sidebar (computers)

On a computer, the left side lists the filters (all posts, videos, favorites, duplicates ...), your saved searches, and
the other pages. The ☰ button at the top makes it narrow (icons only); each browser remembers that. Phones and small
windows keep the ☰ menu at the top right instead.

**Saved searches:** search for something, then type a name under **Saved searches** and press **Save**. It keeps the
search together with the filter and sort you picked, and every computer you use shows it. Hover over one and press ✕
to remove it; your posts are kept.

## New posts

**New posts** (sidebar, or **New** in the row of buttons on a phone) shows what your scrapes saved and you haven't seen
yet, with a count next to it. A post you haven't seen has a small dot, here and everywhere else in the gallery.

You choose what counts as seen, at the top of the list:

- **scroll past it or open it** (the default): a post is seen once it has gone off the top of the screen, or after
  2 seconds on the screen.
- **open it**: scrolling changes nothing, only opening the post does.

This works in every list, not only this one, and is shared by all your devices. The list you have open keeps its posts
while you scroll, turn pages, reload or come back from a post; open **New posts** again for what is still left. **Mark all
as seen** empties it. Add words to the search to look within it. It starts with the last 7 days, and your own uploads and
bookmarked posts aren't in it.

## The bell

The number on 🔔 is how many posts your scrapes saved since you last opened it, without the ones you have seen since. Click it for the list of scrapes, and
click one to see just the posts it saved. Your own uploads and posts saved with the bookmark aren't counted. Opening the
list clears the number on all your devices.

![The bell](screenshots/bell.jpg)

## The gallery (front page)

- **Search** with tags separated by spaces. All of them must match.
  - `-tag` excludes a tag.
  - `type:video` or `type:image` shows only videos or only pictures.
  - `title:word` matches a word in the title.
  - `res:1080p` (from `res:480p` to `res:8k`) goes by the picture's shorter side; the **Resolution** menu adds it for you.
  - A word that isn't a tag is looked for in titles instead (and `-word` hides titles containing it), so `lake`
    finds "Sunset over the lake" even without a *lake* tag.
  - Example: `tag1 tag2 -tag3 type:video`
- **Filters** (in the sidebar and above the pictures; on a phone, the row of buttons under the post count): all posts, videos, images, favorites (all, videos or pictures only),
  possible duplicates, and posts saved with the bookmark. On a phone, swipe the row sideways.
- **Everything / Uploads / Not uploads** narrows it to your own uploads or to scraped posts.
- **Newest / Oldest first** sorts by the date the post was made on the original site (the import time if the site
  gave none). You can also sort by file size.
- **Per row** sets how many posts fit in a row (Auto, 4, 6 or 8 on a computer; Auto, 1, 2 or 4 on a phone).
- **Select** lets you tick posts, then edit their tags, merge them into one post or delete them together.
- Posts with several files show a count badge, and favorites a ★.

## Uploading

![Uploading](screenshots/upload.jpg)

Press **＋ Upload** at the top of the gallery, then choose files or drop them on the box, and type tags separated by
spaces. Tick **put all the files in one post** to keep them together; otherwise each file becomes its own post. Pictures and videos are accepted; iPhone
HEIC photos are turned into JPEG on arrival.

**From the iPhone's Photos app:** the upload window links to a page that walks you through a one-time Apple Shortcut
("Send to …" in the share sheet). It uses a private upload key instead of your login, which only allows adding files.
Make a new key on that page if it ever gets out.

## A post

![A post](screenshots/post.jpg)

- The box under the title shows when the post was made on its site, when you saved it (both in your own time zone), and a link to the original.
- **Tags**: click one to see every post with it. Edit the title and tags in **Edit**, then **Save tags**.
- **★ Favorite** adds it to the favorites filter.
- **Delete a single file** of a multi-file post: hover over it and press its delete button. A deleted file is never
  downloaded again by later scrapes.
- **Set as Background**: choose a picture, crop it to a desktop or phone shape, and save.
- **Possible duplicates**: if another post looks like the same picture, the post page says so. Choose **Keep both**,
  **merge** (moves the tags over and deletes this one), or delete the other.
- **← Prev / Next →** (or the arrow keys) move through the same list you opened the post from: the same search,
  filter and sort. **▦ List** goes back to that list, scrolled to where you were.
- **Delete post** shows the next post in the list straight away. Back still takes you to your list, not to the deleted
  post. The duplicate buttons work the same way: one Back returns to the list.

## The Tags page

![Tags](screenshots/tags.jpg)

Tags are grouped by **type**, then by their first letter (A–Z, 0–9, and # for everything else); use the letter bar
to jump. Click a tag to see its type and post count, open it, change its type, or delete it.

To delete or change many tags at once, press **Select several**. Tick tags one by one, use the **all** button of a
letter, or use **Select all**, then use the bar at the bottom to change their type or delete them. You can also
block tags (they are never added by imports again), make aliases (two names for one tag), and implications
(tagging one tag automatically adds another).

### Tag types

You decide what kinds of tags you have, for example *person*, *artist* and *place*. Each type gets its own section
on the Tags page and its own colour on posts. **other** always exists: every tag without a type of its own goes
there, and on the Tags page it's folded away once you have other types.

Pick types on the first-run page, or at any time under **Tag types** at the bottom of the Tags page: add one, rename
it, change its colour, or delete it (its tags move to other; nothing is lost). Give a single tag a type from its
popup, or many at once with **Select several**. A tag that already has a type keeps it when a later import sees it as
other.

**Typing scraped tags by position.** Many sites list a post's tags in a fixed order, for example the author first,
then the people in the photo, then a general tag. Under **Scraping: type tags by their position** you can choose the
type for the *first* tag, the tags *in between*, and the *last* tag. The scraper and the Save bookmark then type tags
for you. Leave all three on *other* if your sites have no such order.

## The Bin

Deleted posts go to the **Bin** (sidebar or ☰ menu) for 30 days, with their pictures, tags and star. **Restore** puts
one back; **Empty the Bin** removes them all for good.

## Tidying up

- **Tag one by one:** the **Needs tags** filter has a button that shows untagged posts one at a time. Type tags and press
  Enter to save and go on. Under the box are the tags you used last.
- **Possible duplicates:** pictures that look alike are flagged as they come in. **Review** shows each pair side by side
  (← or → keeps that one, **B** keeps both, **S** skips). The other post goes to the Bin and its tags move over.
  **Clear the sure ones** handles near-identical pairs in one go after you've looked at a sample.
- **Failing rescans:** the gallery says so when an auto rescan has failed three times in a row for a day.

## Customize

![Customize](screenshots/customize.jpg)

Open **Customize** from the header (on a phone it's in the ☰ menu):

- **Name and icon** of the app.
- **Tags under posts**: show or hide the tag chips under each post on the front page, separately for computers and
  phones. By default they show on computers and are hidden on phones.
- **Backgrounds**: one for desktops and one for phones, cropped to the right shape. They're stored on the server, so
  every device you use gets them. **✕** removes one.
- **Customize screen →** opens a page for everything about how the app looks, with a live preview:
  - **Ready-made setups** (dark, light and high-contrast). Load one, then change anything. Every setup passes the
    WCAG readability minimums.
  - **Colours for every kind of box**: page, header, cards, info boxes, input boxes, main and other buttons, links
    and dates. Each text colour shows how readable it is on its box (aim for 4.5:1). Click a box in the preview to
    jump to its colours.
  - **Layout**: how much the background picture fades, corner roundness, thumbnail size, outlines around posts and
    tags under posts.

  Colours and layout are saved in that browser, so each device can look different.

## On a phone

<p align="center">
  <img src="screenshots/phone.jpg" width="30%" alt="The gallery on a phone">
  <img src="screenshots/phone-menu.jpg" width="30%" alt="The menu">
  <img src="screenshots/phone-post.jpg" width="30%" alt="A post on a phone">
  <img src="screenshots/phone-select.jpg" width="30%" alt="Selecting posts on a phone">
</p>

- The header is one row: 🔔 shows new posts, 🔍 opens the search box and ☰ opens the menu (Gallery, Scrape, Tags, Customize, Log out).
- **Add it to your Home Screen** to use it like an app: full screen, with its own icon. On an iPhone or iPad the app
  shows the steps once (Share → Add to Home Screen). In the home-screen app, **‹** goes back and **↻** reloads.
- The home-screen app **reopens where you left off**: the last post or list you had open on that device.

## Tips

- Everything (posts, tags, history, backgrounds, name, icon) lives in the data folder; back it up (see
  [install.md](install.md#6-backups)).
