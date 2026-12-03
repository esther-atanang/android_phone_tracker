import base64
import functools
import io
import json
import re
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from random import randint

from flask import (
    Blueprint,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_socketio import emit
from google_play_scraper import app as g_play_app, exceptions
from qrcode import QRCode
from zeroconf import IPVersion, ServiceBrowser, ServiceInfo, ServiceListener, Zeroconf

from . import socketio
from .cache_manager import CacheManager
from .config import get_redis
from .db import get_db, query_db

setup_bp = Blueprint("setup", __name__)

# Android wireless debugging service and pairing details.
TYPE = "_adb-tls-pairing._tcp.local."
NAME = "debug"
PASSWORD = randint(100000, 999999)
FORMAT_QR = "WIFI:T:ADB;S:{name};P:{password};;"
CMD_PAIR = "adb pair {ip}:{port} {code}"
SUCCESS_MSG = "Successfully paired"
MAX_SCROLLS = 100
android_viewclient_kwargs = {"verbose": False}

# ADB and QR helpers


def dump_visible_views(vc):
    """Return every node and its attributes from AndroidViewClient's UI dump."""
    dumped_views = vc.dump(window=-1, sleep=1)
    return [dict(view.map) for view in dumped_views]


def find_adb_device(serial_no):
    """Find the connected ADB transport for a previously paired device identity."""
    if not serial_no:
        return None, "No paired device identity is available"

    listed = subprocess.run(
        ["adb", "devices"], capture_output=True, text=True, timeout=10, check=False
    )

    if listed.returncode:
        return None, (listed.stderr.strip() or "Unable to list ADB devices")[:300]

    # ADB's wireless transport serial includes the pairing identity plus a port.
    prefix = f"adb-{serial_no}-"
    adb_serial = None

    for line in listed.stdout.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 2 and fields[1] == "device":
            candidate = fields[0]
            if candidate == serial_no or candidate.startswith(prefix):
                adb_serial = candidate
                break
    if not adb_serial:
        return (
            None,
            "No connected ADB transport matches this device identity. Pairing alone does not connect the device.",
        )
    return adb_serial, None


def _adb_device_details(serial_no):
    """Read phone properties used when creating the user's saved device record."""
    try:
  
        adb_serial, error = find_adb_device(serial_no)
        if not adb_serial:
            return {"serial_no": serial_no, "error": error}

        result = subprocess.run(
            ["adb", "-s", adb_serial, "shell", "getprop"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"serial_no": serial_no, "error": str(error)[:300]}
    if result.returncode:
        return {
            "serial_no": serial_no,
            "error": (result.stderr.strip() or "Unable to read device properties")[
                :300
            ],
        }
    properties = {}
    for line in result.stdout.splitlines():
        match = re.match(r"\[([^]]+)\]: \[(.*)\]$", line.strip())
        if match:
            properties[match.group(1)] = match.group(2)

    if not properties:
        return {"serial_no": serial_no, "error": "ADB returned no device properties"}

    model = properties.get("ro.product.model", "")
    return {
        "serial_no": serial_no,
        "name": properties.get("ro.product.marketname") or model or serial_no,
        "manufacturer": properties.get("ro.product.manufacturer", ""),
        "model": model,
        "device": properties.get("ro.product.device", ""),
        "product": properties.get("ro.product.name", ""),
        "android_version": properties.get("ro.build.version.release", ""),
        "sdk_version": properties.get("ro.build.version.sdk", ""),
        "build_id": properties.get("ro.build.id", ""),
    }


class ADBListener(ServiceListener):
    """Pair with discovered Android debugging services and cache their identity."""

    def __init__(self, user_id, cache):
        self.user_id = user_id
        self.cache = cache

    def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        pass

    def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        info: ServiceInfo | None = zc.get_service_info(type_, name)
        assert info, f"Service {name} not found."

        self.pair(info)

    def pair(self, info: ServiceInfo) -> None:
        ip_address = info.ip_addresses_by_version(IPVersion.All)[0].exploded
        cmd = CMD_PAIR.format(ip=ip_address, port=info.port, code=PASSWORD)

        process = subprocess.run(cmd.split(" "), capture_output=True)
        stdout = process.stdout.decode()
        serial_no = self.extract_serial(stdout)
        # Keep the short pairing identity; find_adb_device matches it to ADB's
        # full wireless transport serial when setup continues.
        self.cache.set(f"conn_device_serial:{self.user_id}", serial_no)

    def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        pass

    def extract_serial(self, output):
        match = re.search("guid=adb-([A-Za-z0-9]+)-", output)
        if match:
            serial = match.group(1)
            return serial
        return None


def get_qr_code():
    """Build the pairing QR code and return it as a PNG data URI for the page."""
    qr = QRCode(version=1, box_size=10, border=5)
    qr.add_data(FORMAT_QR.format(name=NAME, password=PASSWORD))
    qr.make(fit=True)
    img = qr.make_image(fill_color="#40312b", back_color="#fff9e4")

    buffered = io.BytesIO()
    img.save(buffered, format="PNG")

    img_base64 = base64.b64encode(buffered.getvalue()).decode("utf-8")
    data_uri = f"data:image/png;base64,{img_base64}"
    return data_uri


@setup_bp.before_app_request
def load_logged_user():
    user = session.get("user_id")

    if not user:
        g.user = None
    else:
        g.user = query_db("SELECT * FROM account WHERE id = ?", (user,), True)


# Route access checks
def login_setup_required(view):
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            return redirect(url_for("auth.login"))

        setup = int(g.user["setup"])
        if setup >= 4:
            return redirect(url_for("dashboard.homepage"))
        return view(**kwargs)

    return wrapped_view


@socketio.on("qrcode scan event")
def qrcode_scanned(data):
    """Watch for the phone's pairing service and notify the setup page when found."""
    seen = set()
    zeroconf = Zeroconf()
    user_id = session["user_id"]
    cache = CacheManager(get_redis())
    listener = ADBListener(user_id, cache)
    ServiceBrowser(
        zeroconf,
        TYPE,
        listener=listener,
        handlers=[lambda zeroconf, service_type, name, state_change: seen.add(name)],
    )

    while len(seen) == 0:
        continue

    serial_no = cache.get(f"conn_device_serial:{user_id}")
    emit("Device found", serial_no)

    zeroconf.close()


@setup_bp.route("/setup", methods=["GET", "POST"])
@login_setup_required
def setup():
    """Render the active setup step or save the data submitted for that step."""
    message = None
    error = None
    user_id = g.user["id"]
    email = g.user["email"]
    step = g.user["setup"]
    done = g.user["done"]
    cache = CacheManager(g.redis)
    db = get_db()
    serial_no = cache.get(f"conn_device_serial:{user_id}")
    context = {"current_step": step, "qrcode": None}
    next_step = step + 1
    query = (
        "UPDATE account SET setup = ?, done = ? WHERE email = ?",
        (next_step, next_step, email),
    )

    # If the saved phone is no longer connected, reset setup so the user can pair
    # it again. Returning a redirect makes the browser load the reset step with GET.
    if step > 0 and session.get("device_conn"):
        try:
            adb_serial, adb_error = find_adb_device(session.get("device_conn"))
        except (OSError, subprocess.TimeoutExpired) as exc:
            adb_serial, adb_error = None, str(exc)

        if not adb_serial:
            db.execute(
                "UPDATE account SET setup = ?, done = ? WHERE email = ?",
                (0, 0, email),
            )
            db.commit()
            session.pop("device_conn", None)
            return redirect(url_for("setup.setup"))

    if request.method == "GET":
        if int(step) == 0:
            context["qrcode"] = get_qr_code()
        elif int(step) == 1:
            # Cache the phone's launcher package list and app store results so
            # paging through candidate apps does not repeat the expensive lookups.
            cache_apps_key = f"{user_id}:apps"
            page = request.args.get("page", default=1, type=int)
            cache_packages_key = f"{user_id}:packages"
            cache_pending_apps_key = f"{user_id}:pending-apps"
            cache_inventory_key = f"{user_id}:{serial_no}:launcher-packages"
            cache_ttl = 1000
            inventory_ttl = 86400
            seen_items = cache.get(cache_apps_key) or []
            seen_package_names = set(cache.get(cache_packages_key) or [])
            items_per_page = 8
            pending = []
            context["total_pages"] = page
            package_names = cache.get(cache_inventory_key)
            context["page"] = page

            if seen_items:
                for item in seen_items:
                    if item["page"] == page:
                        context["apps"] = item["items"]

            # If no apps were added
            if context.get("apps") is None:

                if not package_names:
                    # Get launcher apps installed on the connected phone.
                    try:
                        cmd = r"""adb shell cmd package query-activities \
                -a android.intent.action.MAIN \
                -c android.intent.category.LAUNCHER \
                | sed -n 's/.*packageName=\([^ ]*\).*/\1/p' \
                | sort -u"""
                        result = subprocess.run(
                            cmd,
                            shell=True,
                            capture_output=True,
                            text=True,
                            timeout=10,
                            check=True,
                        )

                        package_names = sorted(set(result.stdout.splitlines()))

                        cache.set(
                            cache_inventory_key,
                            package_names,
                            ttl=inventory_ttl,
                        )
                    except (
                        OSError,
                        subprocess.CalledProcessError,
                        subprocess.TimeoutExpired,
                    ) as err:
                        package_names = []

                if package_names is not None:
                    items = cache.get(cache_pending_apps_key) or []
                    cache.set(cache_pending_apps_key, [], ttl=cache_ttl)

                    # Look up a handful of package IDs at once. Large package
                    # lists otherwise lead to a long chain of serial requests.
                    candidates = [
                        pn for pn in package_names if pn not in seen_package_names
                    ]
                    batch_size = 16

                    with ThreadPoolExecutor(max_workers=8) as executor:
                        for offset in range(0, len(candidates), batch_size):
                            if len(items) >= items_per_page:
                                # Stop once this page has enough results to display.
                                break
                            batch = candidates[offset : offset + batch_size]
                            batch_apps = []
                            futures = {
                                executor.submit(
                                    g_play_app, pn, lang="en", country="us"
                                ): pn
                                for pn in batch
                            }
                            for future in as_completed(futures):
                                pn = futures[future]
                                try:
                                    result = future.result()
                                    if result and result.get("appId") == pn:
                                        batch_apps.append(
                                            {
                                                "title": result["title"],
                                                "icon": result["icon"],
                                                "packageName": pn,
                                            }
                                        )
                                except exceptions.NotFoundError:
                                    pass
                                except (TypeError, KeyError, ValueError):
                                    # Ignore malformed or unavailable store entries.
                                    pass
                                finally:
                                    seen_package_names.add(pn)

                            items.extend(batch_apps)

                    if len(items) >= items_per_page:
                        next_items = items[items_per_page:]
                        pending = next_items
                        items = items[:items_per_page]
                        cache.set(
                            cache_pending_apps_key,
                            next_items,
                            ttl=cache_ttl,
                        )

                    if len(items) > 0:
                        seen_items.append({"page": page, "items": items})
                        cache.set(
                            cache_apps_key,
                            seen_items,
                            ttl=cache_ttl,
                        )
                        context["apps"] = items

                    cache.set(
                        cache_packages_key, list(seen_package_names), ttl=cache_ttl
                    )

            if (
                len(package_names) == len(seen_package_names)
                and (len(pending) == 0)
                and page == len(seen_items)
            ):
                context["last_page"] = True

    if request.method == "POST":

        if step == 0:
            if not serial_no:
                error = "No connected phone found. Pair your phone and try again."

            elif done > step and session.get("device_conn"):
                db.execute(
                    "UPDATE account SET setup = ? WHERE email = ?", (done, email)
                )
                db.commit()
                return jsonify(success=True, next_url=url_for("setup.setup"))

            elif session.get("device_conn"):
                # The phone record already exists; persist the step change and
                # let the client navigate to setup again for a fresh GET.
                try:
                    db.execute(*query)
                    db.commit()
                    return jsonify(success=True, next_url=url_for("setup.setup"))
                except db.IntegrityError:
                    error = "Something went wrong, Please try again later."
            else:
                details_id = str(uuid.uuid4())
                details = _adb_device_details(serial_no)

                if details.get("error"):
                    return jsonify(error=details["error"]), 409

                try:
                    db.execute(
                        "INSERT INTO devices (id, device_owner, device_name, serial_number, manufacturer, model, device_type, android_version, sdk_version, build_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            details_id,
                            user_id,
                            details["name"],
                            details["serial_no"],
                            details["manufacturer"],
                            details["model"],
                            details["device"],
                            details["android_version"],
                            details["sdk_version"],
                            details["build_id"],
                        ),
                    )
                    session["device_conn"] = details["serial_no"]
                    db.execute(*query)
                    db.commit()
                    # The page uses fetch() for this POST, so return a URL for
                    # JavaScript to navigate to instead of an HTTP redirect.
                    return jsonify(success=True, next_url=url_for("setup.setup"))
                except db.IntegrityError as err:
                    error = "Device was previously added."

        elif step == 1:
            if not request.is_json:
                error = "The content type must be application/json"
            else:
                payload = request.get_json()
                if payload is None:
                    error = "Invalid JSON payload"
                data = payload.get("tracked_apps")

                if data is None or len(data) == 0:
                    # show a message perharps saying that the list is empty
                    message = "No apps selected for tracking"
                else:
                    # Save each selected app, then persist the next setup step.
                    for app in data:
                        try:
                            tracked_app_id = str(uuid.uuid4())
                            db.execute(
                                "INSERT INTO tracked_apps (id, connected_user, app_path, app_icon, app_name) VALUES (?,?,?,?,?)",
                                (
                                    tracked_app_id,
                                    user_id,
                                    app["packageName"],
                                    app["icon"],
                                    app["title"],
                                ),
                            )
                            db.execute(*query)
                            context["current_step"] = int(step) + 1
                            db.commit()
                        except db.IntegrityError:
                            error = "App already added to tracking list."
                            continue
        elif step == 2:
            if not request.is_json:
                error = "The content type must be application/json"
            else:
                payload = request.get_json()
                if payload is None:
                    error = "Invalid JSON payload"

                start = payload.get("starttime")
                end = payload.get("endtime")

                if start is None or end is None:
                    error = "You did not select a workwindow"
                else:
                    try:

                        start_dt = datetime.fromtimestamp(
                            int(start) / 1000, tz=timezone.utc
                        ).strftime("%Y-%m-%d %H:%M:%S")
                        end_dt = datetime.fromtimestamp(
                            int(end) / 1000, tz=timezone.utc
                        ).strftime("%Y-%m-%d %H:%M:%S")
                        query = (
                            "UPDATE account SET work_start_time = ?, "
                            "work_end_time = ?, setup = ?, done = ? WHERE email = ?"
                        )
                        db.execute(
                            query,
                            (start_dt, end_dt, next_step, next_step, email),
                        )
                        context["current_step"] = next_step
                        db.commit()
                    except (TypeError, ValueError, OverflowError, OSError):
                        error = "starttime and endtime must be valid Unix timestamps in milliseconds"
                    except db.IntegrityError:
                        error = "Could not save the work window. Please try again."
        elif step == 3:

            if not request.is_json:
                error = "The content type must be application/json"
            else:
                payload = request.get_json()
                if payload is None:
                    error = "Invalid JSON payload"

                data = payload.get("weekdays")

                if data is None:
                    error = "You did not select your workdays"
                else:
                    try:
                        query = (
                            "UPDATE account SET workdays = ?, setup = ?, "
                            "done = ? WHERE email = ?"
                        )
                        db.execute(
                            query, (json.dumps(data), next_step, next_step, email)
                        )
                        context["current_step"] = next_step
                        db.commit()
                        return jsonify(success=True, next_url=url_for("dashboard.homepage"))
                    except db.IntegrityError as err:
                        pass

        if message:
            flash(message, "success")
        if error:
            return jsonify(error=error), 409  # This is kind of wrong.
        return jsonify(success=True)
    return render_template("setup.html", **context)
