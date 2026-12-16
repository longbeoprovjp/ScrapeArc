"""Key/value settings stored in the database."""



def get_setting(c, key: str, default=None):
    r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def set_setting(c, key: str, value: str) -> None:
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, value))
