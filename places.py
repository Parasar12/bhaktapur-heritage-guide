"""Reads the place files in the data/ folder.

Every place is one text file that starts like this:
    Place: <name> (<other names>)
    Area: <one of the AREAS below>
    Map: <latitude>, <longitude>      (leave this line out if you don't have a source for it)
"""
import glob

# The groups on the Places page, in the order they are shown
AREAS = [
    "Durbar Square and Taumadhi",
    "Dattatreya and the east",
    "Squares, ponds and river",
    "Madhyapur Thimi",
    "Changunarayan and Nagarkot",
    "Suryabinayak and the south",
]


def load_places(folder="data"):
    """Return a list of places: name, area, position (None if it isn't known) and a sentence about it."""
    places = []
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
        places.append({"name": top["Place"].split(" (")[0], "area": top["Area"],
                       "position": position, "about": about})
    return places
