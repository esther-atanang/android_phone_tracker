import json
from pathlib import Path

from com.dtmilano.android.viewclient import ViewClient


OUTPUT_FILE = Path("app_drawer_dump.json")
MAX_SCROLLS = 100


kwargs1 = {"verbose": False}
device, serialno = ViewClient.connectToDeviceOrExit(**kwargs1)

# kwargs2 = {"useuiautomatorhelper": True, "debug": {}}
vc = ViewClient(device, serialno)

# Open the app drawer with an upward swipe from the home screen.
screen = device.display
width = screen["width"]
height = screen["height"]
device.drag(
    (width // 2, int(height * 0.85)),
    (width // 2, int(height * 0.20)),
    duration=400,
)


def dump_visible_views():
    """Return every node and its attributes from AndroidViewClient's UI dump."""
    dumped_views = vc.dump(window=-1, sleep=1)
    # UiAutomator dumps expose text, content description, resource ID, class,
    # package, bounds, and interaction flags on each View's map.
    return [dict(view.map) for view in dumped_views]


pages = []
seen_pages = set()

for page_number in range(MAX_SCROLLS + 1):
    views = dump_visible_views()
    signature = json.dumps(views, sort_keys=True, ensure_ascii=False)

    # The same full hierarchy twice means the drawer did not scroll further
    # (normally because the last row has reached the bottom).
    if signature in seen_pages:
        break
    seen_pages.add(signature)
    pages.append({"page": page_number, "views": views})

    if page_number == MAX_SCROLLS:
        break

    device.drag(
        (width // 2, int(height * 0.80)),
        (width // 2, int(height * 0.30)),
        duration=400,
    )

OUTPUT_FILE.write_text(
    json.dumps({"serial": serialno, "pages": pages}, indent=2, ensure_ascii=False)
    + "\n",
    encoding="utf-8",
)
print(f"Saved {len(pages)} app-drawer dumps to {OUTPUT_FILE.resolve()}")
