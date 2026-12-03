from flask import Blueprint, render_template, abort, request, flash, redirect, url_for, session, g
from jinja2 import TemplateNotFound

from .db import query_db, get_db

from .cache_manager import CacheManager

import uuid
import random

from datetime import datetime
from zoneinfo import ZoneInfo

from flask_mail import Message

from werkzeug.security import check_password_hash, generate_password_hash

auth_bp = Blueprint('auth', __name__, url_prefix="/auth")

# """
# TODO
#     1. Add the try again for code verification
#     2. Add the forgot password endpoint
#     3. The email sending is not working
#     4. Send out a timer too for email verify.
#      5. Add a timestamp so I can know when specifically a user joined.


# """

@auth_bp.route('/login', methods=["GET", "POST"])
def login():
    try:
        if request.method == 'POST':
            error = None
            mail = g.mail
            cache = CacheManager(g.redis)
            email = request.form['email']
            password = request.form['password']

            if not email:
                error = "Email is required."
            elif not password:
                error = "Password is required."

            if not error:
                user = query_db("SELECT * FROM account WHERE email = ?", [email], one = True)   

                if user is None:
                    error = "User not found."
                elif not check_password_hash(user['password'], password):
                    error = 'Incorrect password.'
                else:
                    session.clear()
                    

                    if int(user['verified']) == 0:
                        cache_key = f'user_code:{email}'
                        code = random.randint(100000, 999999)
                        current_time = datetime.now(ZoneInfo("UTC"))
                        session['email'] = email
                        session['otp:created'] = current_time
                        msg = Message(
                            subject="Hello from the other side!",
                            sender="ryanna780y@gmail.com",
                            recipients=["estheratanang@gmail.com"],
                        )
                        msg.body = f"Here's the code for Phonepal {code}, lmk if it works"
                        mail.send(msg)

                        cache.set(cache_key, code)   
                        return redirect(url_for('auth.verify_user'))
                    else:
                        session['user_id'] = user['id']
                        # I have to check if the user has done the intial setup, if not redirect to the setup page, if they have then redirect them to the homepage
                        return redirect(url_for('dashboard.homepage'))

            flash(error, category='error')

        return render_template('/auth/login.html')
    except TemplateNotFound:
        abort(404)


@auth_bp.route("/signup", methods=["GET", "POST"])
def signup():
    try:
        if request.method == "POST":
            error = None
            cache = CacheManager(g.redis)
            mail = g.mail
            username = request.form['name']
            email = request.form['email']
            db = get_db()
            password = request.form['password']

            if not username:
                error = "Username is required."
            elif not password:
                error = "Password is required."
            elif not email:
                error = "Email address is required"

            if not error:
        
                try:
                    user_id = str(uuid.uuid4())
                    db.execute(
                        "INSERT INTO account (id, email, username, password) VALUES (?, ?, ?, ?)",
                        (user_id,email, username, generate_password_hash(password) )
                    )

                    db.commit()
                except db.IntegrityError:
                    error = f"User {email} is already registered."
                else:
                    session['email'] = email
                    cache_key = f'user_code:{email}'
                    code = random.randint(100000, 999999)
                    #I'm thinking of putting a try and cache block here.
                    current_time = datetime.now(ZoneInfo("UTC"))
                    session['otp:created'] = current_time
                    msg = Message(
                    subject="Hello from the other side!",
                    sender="ryanna780y@gmail.com",
                    recipients=["estheratanang@gmail.com"],
                )
                    msg.body = f"Here's the code for Phonepal {code}, lmk if it works"
                    mail.send(msg)

                    cache.set(cache_key, code)
                        
                    return redirect(url_for("auth.verify_user"))
                
            flash(error,category="error")

        return render_template("/auth/signup.html")
    except TemplateNotFound:
        abort(404) 


@auth_bp.route("/verify-code", methods=["GET", "POST"])
def verify_user():
    try:
        
        if request.method == "POST":
            error = None
            db = get_db()
            cache = CacheManager(g.redis)
            email = session['email']
            cache_key = f'user_code:{email}'
            code = request.form['code']

            if not code:
                error = "Code is required."
            
            if code:
                value = cache.get(cache_key)
                if value is None:
                    error = "Code doesn't exist." #I am thinking of throwing a forbidden error instead.
                elif value:
                    if int(value) == int(code):
                        # update the verification to true
                        user = db.execute('UPDATE account SET verified = ? WHERE email = ? RETURNING id', (1, email))
                        
                        session["user_id"] =  user.fetchone()[0] 
                        
                        db.commit()
                        #I need to show a logged in successfully
                        return redirect(url_for("dashboard.homepage"))
                    else:
                        error = "Invalid verification code."
            
            flash(error)
            
        return render_template("/auth/verify.html")
    except TemplateNotFound:
        abort(404)

#Add the codes for these endpoints, and also restart the entire db to add in the timestamps
@auth_bp.route("/resend-code")
def resend_code():
    pass

@auth_bp.route("forgot-password")
def forgot_password():
    pass

@auth_bp.route("reset-password")
def reset_password():
    pass