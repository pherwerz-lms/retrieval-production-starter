"""Who is asking? A signed token names the person. Branch and role are looked up for every request."""

import jwt

from .settings import TOKEN_KEY

USERS = [("bola", "yaba", "desk"), ("tunde", "yaba", "technician"), ("kemi", "yaba", "manager"),
         ("amaka", "ikeja", "desk"), ("musa", "ikeja", "technician"), ("ngozi", "ikeja", "manager"),
         ("yinka", "ibadan", "desk"), ("sade", "ibadan", "technician"), ("femi", "ibadan", "manager")]


def make_token(name):
    """For practice, it is valid until 2100. A real one lives for minutes."""
    return jwt.encode({"sub": name, "exp": 4102444800}, TOKEN_KEY, algorithm="HS256")


def read_token(token):
    """The name in the token, or None if the token is not ours or has run out."""
    try:
        return jwt.decode(token, TOKEN_KEY, algorithms=["HS256"])["sub"]
    except (jwt.InvalidTokenError, KeyError):
        return None


def find_user(db, name):
    row = db.execute("SELECT name, branch, role FROM users WHERE name = %s", (name,)).fetchone()
    return dict(zip(("name", "branch", "role"), row)) if row else None
