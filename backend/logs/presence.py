"""
Présence des utilisateurs connectés en WebSocket (Redis, sorted set).
Score = dernier signe de vie : une connexion coupée brutalement disparaît seule.
"""
import time

KEY = "ws:presence"
TIMEOUT = 20  # secondes sans signe de vie


def touch(client, username, channel):
    client.zadd(KEY, {f"{username}|{channel}": time.time()})


def leave(client, username, channel):
    client.zrem(KEY, f"{username}|{channel}")


def connected_users(client):
    """Nombre d'utilisateurs distincts connectés"""
    client.zremrangebyscore(KEY, 0, time.time() - TIMEOUT)
    return len({member.split("|", 1)[0] for member in client.zrange(KEY, 0, -1)})
