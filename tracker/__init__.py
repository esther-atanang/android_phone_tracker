import os

from flask import Flask, render_template, g, session
from flask_socketio import SocketIO, emit

from dotenv import load_dotenv

from flask_mail import Mail, Message

from .config import get_redis

from .db import query_db


socketio = SocketIO()

def create_app(test_config=None):
    load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

    app = Flask(__name__, instance_relative_config=True)

    app.config.from_mapping(
        SECRET_KEY="dev",
        DATABASE=os.path.join(app.instance_path, "flask.sqlite"),
        MAIL_SERVER=os.getenv("MAIL_SERVER"),
        MAIL_DEBUG=False,
        MAIL_PORT=587,
        MAIL_USE_TLS=True,
        MAIL_USE_SSL=False,
        MAIL_USERNAME=os.getenv("MAIL_USERNAME"),
        MAIL_PASSWORD=os.getenv("MAIL_USER_PASS"),
    )

    mail = Mail(app)
    socketio.init_app(app)

    if test_config is None:
        app.config.from_pyfile("config.py", silent=True)
    else:
        app.config.from_mapping(test_config)

    os.makedirs(app.instance_path, exist_ok=True)

    from . import db, auth, setup, dashboard

    db.init_app(app)

    app.register_blueprint(auth.auth_bp)
    app.register_blueprint(setup.setup_bp)
    app.register_blueprint(dashboard.dashb_bp)

    @socketio.on('connect')
    def connect(data):
        print("Successfully Connected")

    @app.errorhandler(404)
    def page_not_found(e):
        return render_template("errors/404.html"), 404

    @app.before_request
    def before_request():
        g.redis = get_redis()
        g.mail = mail
       

    return app

if __name__ == '__main__':
    app = create_app()
    socketio.run(app)
