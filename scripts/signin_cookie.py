"""A sign-in cookie for a server on this computer, to try it without Google: signs in as
EMAIL (an account made for it if new) with the key in the server's data folder. The site's
own key stays on its volume, so this works for local servers only.

usage: uv run python scripts/signin_cookie.py DATA_DIR EMAIL
  then: READABLEMUSIC_COOKIE=<printed value> scripts/try_server.sh http://127.0.0.1:8000 score.pdf out/
  or, in a browser, a cookie named "signin" with that value.
"""

import base64
import json
import sys
from pathlib import Path

from itsdangerous import TimestampSigner

from readablemusic import accounts

data, email = Path(sys.argv[1]), sys.argv[2]
with accounts.database(data) as db:
    number = accounts.sign_in(db, f"local {email}", email, email.split("@")[0])
# as Starlette's SessionMiddleware signs its cookie
session = base64.b64encode(json.dumps({"account": number}).encode("utf-8"))
print(TimestampSigner(accounts.session_key(data)).sign(session).decode("utf-8"))
