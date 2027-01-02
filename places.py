"""Reads the place files in the data/ folder.

Every place is one text file that starts like this:
    Place: <name> (<other names>)
    Area: <one of the AREAS below>
    Map: <latitude>, <longitude>      (leave this line out if you don't have a source for it)
"""
import glob
import json
import os

# The groups on the Places page, in the order they are shown
AREAS = [
    "Durbar Square and Taumadhi",
    "Dattatreya and the east",
    "Squares, ponds and river",
    "Madhyapur Thimi",
    "Changunarayan and Nagarkot",
    "Suryabinayak and the south",
]


PHOTO_FOLDER = "static/photos"


def load_photos():
    """Photo credits by file name, e.g. "nyatapola_temple" for static/photos/nyatapola_temple.jpg."""
    with open(PHOTO_FOLDER + "/credits.json", encoding="utf-8") as f:
        return json.load(f)


def load_places(folder="data"):
    """Return a list of places: name, area, position (None if it isn't known) a sentence about it,
    and its photo with credits (None if there isn't one)."""
    places = []
    photos = load_photos()
    for path in sorted(glob.glob(folder + "/*.txt")):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        lines = text.split("\n")
        # Read the "Name: value" lines at the top of the file
        top = dict(line.split(": ", 1) for line in lines[:3] if ": " in line)
        position = None
        if "Map" in top:
            latitude, longitude = top["Map"].split(",")
            position = (float(latitude), float(longitude))
        # The first sentence of the first section says what the place is
        first_section = text.split("\n\n")[1]
        about = first_section.split("\n")[1].removeprefix("- ").removeprefix("Name: ").split(". ")[0].rstrip(".") + "."
        # Use only the main name, e.g. "Pottery Square" instead of "Pottery Square (Talako / Talakwa)"
        file = os.path.basename(path)[:-len(".txt")]
        places.append({"file": file, "name": top["Place"].split(" (")[0], "area": top["Area"],
                       "position": position, "about": about, "photo": photos.get(file)})
    return places
