from flask import render_template, Blueprint, session, g, redirect, url_for

from .db import query_db

import functools

dashb_bp = Blueprint("dashboard", __name__)


@dashb_bp.before_app_request
def load_logged_user():
    user = session.get("user_id")

    if not user:
        g.user = None
    else:
        g.user = query_db("SELECT * FROM account WHERE id = ?", (user,), True)


def login_setup_required(view):
    @functools.wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.user == None:
            return redirect(url_for("auth.login"))
        else:
            setup = int(g.user["setup"])
            if setup < 4:
                return redirect(url_for("setup.setup"))
            return view(*args, **kwargs)

    return wrapped_view


@dashb_bp.route("/")
@login_setup_required
def homepage():
    return "Message not sent"
