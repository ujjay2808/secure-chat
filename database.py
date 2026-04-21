import json
import os
import threading

DB_FILE = "users.json"
_lock = threading.Lock()

# ===== LOAD USERS =====
def load_users():
    with _lock:
        if not os.path.exists(DB_FILE):
            return {}
        with open(DB_FILE, "r") as f:
            return json.load(f)

# ===== SAVE USERS =====
def save_users(users):
    with _lock:
        with open(DB_FILE, "w") as f:
            json.dump(users, f, indent=2)

# ===== REGISTER =====
def register_user(username, password):
    users = load_users()
    if username in users:
        return False
    users[username] = password
    save_users(users)
    return True

# ===== LOGIN =====
def login_user(username, password):
    users = load_users()
    return users.get(username) == password

# ===== CHAT HISTORY (in-memory) =====
chat_history = {}

def save_message(sender, receiver, msg):
    key = tuple(sorted([sender, receiver]))
    chat_history.setdefault(key, []).append(msg)

def get_history(user1, user2):
    key = tuple(sorted([user1, user2]))
    return chat_history.get(key, [])