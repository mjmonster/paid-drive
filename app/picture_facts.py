"""A picture's size and main colour, known before it loads, so that the posts page never jumps.

Worked out the first time a picture is listed and then kept (Memoization): pictures from before this need no extra step.
"""
import io

from PIL import Image, UnidentifiedImageError

NOTHING = {"width": None, "height": None, "tone": None}


def _look(data: bytes) -> dict:
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            if image.getexif().get(0x0112, 1) >= 5:          # a phone held sideways: shown turned
                width, height = height, width
            image.draft("RGB", (64, 64))                     # a JPEG is then read at a fraction of its size
            red, green, blue = image.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        return {"width": width, "height": height, "tone": f"#{red:02x}{green:02x}{blue:02x}"}
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return NOTHING


def of(db, wanted) -> dict:
    """{key: facts}. ``wanted`` is {key: how to read the picture}; a key changes when the picture does."""
    marks = ",".join("?" * len(wanted))
    with db.connection() as con:
        known = {row["key"]: {name: row[name] for name in NOTHING} for row in con.execute(f"SELECT * FROM picture_facts WHERE key IN ({marks})", tuple(wanted))}
    new = {}
    for key in wanted.keys() - known.keys():
        try:
            new[key] = _look(wanted[key]())
        except (OSError, ValueError):                        # the file is missing for now: asked again next time
            known[key] = NOTHING
    if new:
        with db.transaction() as con:
            con.executemany("INSERT OR IGNORE INTO picture_facts(key,width,height,tone) VALUES(?,?,?,?)", [(key, *facts.values()) for key, facts in new.items()])
    return known | new
