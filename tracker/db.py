import sqlite3

import click
from flask import g
from flask import current_app

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        DB_URL = current_app.config.get('DATABASE') or ''
        db = g._database = sqlite3.connect(DB_URL, detect_types=sqlite3.PARSE_DECLTYPES)
        g._database.row_factory = sqlite3.Row
        
    return db

def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()
        
def init_db():
    with current_app.app_context():
        db = get_db()
        with current_app.open_resource('schema.sql', mode='r', encoding="utf8") as f:
            db.cursor().executescript(f.read())
        db.commit()
        
@click.command('init-db')
def init_db_command():
    init_db()
    click.echo('Initialized the database.')
    
def init_app(app):
    app.teardown_appcontext(close_connection)
    app.cli.add_command(init_db_command)

def query_db(query, args=(), one=False):
    
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return rv[0] if rv else None if one else rv