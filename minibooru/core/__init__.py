"""Core of the mini tag site: schema, tag normalisation, ingest, search.

Concepts worth studying (same ideas Danbooru/Szurubooru use):
  * posts / tags / post_tags         many-to-many tagging
  * tag categories                   tags are grouped and coloured
  * aliases                          'jelly fish' -> jellyfish (resolved on input and search)
  * implications                     tagging 'robin' also tags 'bird'
  * sha256 de-duplication            same file twice = one post, tags merged
"""

import os
from pathlib import Path

DATA = Path(os.environ.get("MINIBOORU_DATA", "data/minibooru"))

# Everything below is re-exported, so `core.<name>` works as it did when this was one file.
from .base import base_dir  # noqa: E402
from .settings import get_setting, set_setting  # noqa: E402
from .tagtypes import (  # noqa: E402
    add_type, clean_type_name, _color, delete_type, edit_type, _LEGACY_CREATOR, _LEGACY_IDOL, _legacy_type,
    LEGACY_TYPES, OTHER, OTHER_COLOR, set_tag_rule, set_tag_types, tag_rule, tag_type, tag_types, TYPE_COLORS,
    type_names,
)
from .tags import (  # noqa: E402
    add_alias, add_implication, add_tags, bulk_tags, delete_tag, english_tags, expand_implications,
    get_or_create_tag, is_english_tag, lookup_tag, normalize_tag, post_tags, set_tags, tags_for_posts, UPLOAD_TAG,
)
from .db import (  # noqa: E402
    connect, DATA_MARKER, data_ready, FAIL_HOURS, FAIL_RUNS, failing_watches, _has_posts, LATEST_DB_VERSION,
    _migrate_tag_types, _migrate_type_order, _migrate_upload_tag, SCHEMA,
)
from .files import (  # noqa: E402
    add_media, file_sha, fill_file_sizes, heic_to_jpeg, ingest, is_deleted_file, note_size, post_files, _store,
    video_thumb,
)
from .trash import (  # noqa: E402
    delete_post, purge_trash, remove_file, _remove_file_if_unused, restore_post, TRASH_DAYS, _trash_paths,
)
from .dups import (  # noqa: E402
    closest_files, collapse_copies, _img_hash, merge_posts, pairs_digest, resolve_duplicate, _same_shape, sure_duplicates,
    SURE_MAX_DIST,
)
from .branding import (  # noqa: E402
    background_path, background_versions, BG_SLOTS, brand_info, branding_dir, clean_site_name, DEFAULT_NAME,
    ICON_FILES, make_icon_set, NEW_INSTALL_DIM, reset_icon, set_background, set_icon, upload_key,
)
from .news import (
    mark_seen, new_among, new_posts, news_runs, open_new_posts, see_all_new, see_posts, SEEN_RULES, seen_rule, start_news, unread_posts,
)
from .searches import delete_search, save_search, saved_searches, search_link
from .search import (  # noqa: E402
    BOOKMARK_SQL, DUP_SQL, _filters, keyword_match, _like, neighbors, parse_query, PER_PAGE, _POST_BYTES, RES_BANDS,
    new_at, search, SORT_LABELS, SORTS, SOURCES, title_words, UNTAGGED_SQL, VIEWS,
)
