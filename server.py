from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit
from crypto import encrypt_message, decrypt_message, hash_password, hash_message, generate_pair_key
from database import register_user, login_user, save_message, get_history
from datetime import datetime
import socket

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secure-chat-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

online_users = {}   # sid -> username
user_sids = {}      # username -> sid
active_users = {}   # username -> sid
pair_keys = {}      # (user1, user2) sorted tuple -> 16 bytes AES key
group_key = generate_pair_key()  # AES key for broadcast channel (rotates on membership change)

@app.route('/')
def index():
    return render_template('index.html')

# ===== HELPER: get or create AES key for a user pair =====
def get_pair_key(user1, user2):
    """Return the AES-128 key for a pair of users, creating one if needed."""
    key = tuple(sorted([user1, user2]))
    if key not in pair_keys:
        pair_keys[key] = generate_pair_key()
    return pair_keys[key]

# ===== HELPER: rotate group key (forward secrecy) =====
def rotate_group_key():
    """Generate a new group AES key when membership changes.
    This ensures:
    - Users who leave cannot decrypt future group messages (forward secrecy)
    - Users who join cannot decrypt past group messages (backward secrecy)
    """
    global group_key
    group_key = generate_pair_key()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Group key rotated (new members: {list(user_sids.keys())})")

# ===== REGISTER =====
@socketio.on('register')
def handle_register(data):
    username = data.get('username', '').strip()
    password = data.get('password', '')
    if not username or not password:
        emit('auth', {'msg': '❌ Username and password required'})
        return
    if register_user(username, hash_password(password)):
        emit('auth', {'msg': '✅ Registered successfully'})
    else:
        emit('auth', {'msg': '❌ User already exists'})

# ===== LOGIN =====
@socketio.on('login')
def handle_login(data):
    username = data.get('username', '').strip()
    password = data.get('password', '')
    if not username or not password:
        emit('auth', {'msg': '❌ Username and password required'})
        return

    if username in active_users:
        emit('auth', {'msg': '❌ User already logged in on another device'})
        return

    if login_user(username, hash_password(password)):
        online_users[request.sid] = username
        user_sids[username] = request.sid
        active_users[username] = request.sid

        emit('auth', {'msg': f'✅ Welcome {username}', 'username': username})
        broadcast_users()
        rotate_group_key()  # New member → rotate for backward secrecy
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {username} logged in (sid={request.sid})")
    else:
        emit('auth', {'msg': '❌ Invalid credentials'})

# ===== BROADCAST USER LIST =====
def broadcast_users():
    users = list(user_sids.keys())
    socketio.emit('users', users)

# ===== LOAD HISTORY =====
@socketio.on('load_history')
def handle_load_history(data):
    username = online_users.get(request.sid)
    if not username:
        return
    other = data.get('with', '')
    if not other:
        return
    history = get_history(username, other)
    emit('chat_history', history)

# ===== SEND MESSAGE =====
@socketio.on('send_message')
def handle_send_message(data):
    # Get sender from the authenticated session, not from client data
    sender = online_users.get(request.sid)
    if not sender:
        emit('error', {'msg': 'Not authenticated'})
        return

    receiver = data.get('to', '')
    msg = data.get('message', '')

    if not receiver or not msg:
        emit('error', {'msg': 'Missing receiver or message'})
        return

    # Get (or create) the AES key for this pair
    aes_key = get_pair_key(sender, receiver)
    aes_key_hex = aes_key.hex()

    # Encrypt the message server-side
    encrypted = encrypt_message(msg, aes_key)

    # Compute integrity hash of the plaintext
    msg_hash = hash_message(msg)

    payload = {
        'from': sender,
        'to': receiver,
        'encrypted': encrypted,
        'enc_key': aes_key_hex,
        'hash': msg_hash,
        'time': datetime.now().strftime("%H:%M")
    }

    # Save to in-memory history
    save_message(sender, receiver, payload)

    # Send to receiver (if online)
    receiver_sid = user_sids.get(receiver)
    if receiver_sid:
        emit('receive', payload, room=receiver_sid)

    # Send back to sender
    emit('receive', payload, room=request.sid)

    print(f"[{datetime.now().strftime('%H:%M:%S')}] {sender} -> {receiver}: (encrypted)")

# ===== SEND GROUP MESSAGE (Broadcast Channel) =====
@socketio.on('send_group_message')
def handle_send_group_message(data):
    sender = online_users.get(request.sid)
    if not sender:
        emit('error', {'msg': 'Not authenticated'})
        return

    msg = data.get('message', '')
    if not msg:
        emit('error', {'msg': 'Empty message'})
        return

    # Encrypt with the current group AES key
    encrypted = encrypt_message(msg, group_key)
    msg_hash = hash_message(msg)

    payload = {
        'from': sender,
        'to': '__broadcast__',
        'encrypted': encrypted,
        'enc_key': group_key.hex(),
        'hash': msg_hash,
        'time': datetime.now().strftime("%H:%M"),
        'group': True
    }

    # Broadcast to ALL online users (including sender)
    socketio.emit('group_receive', payload)
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {sender} -> [BROADCAST]: (encrypted)")

# ===== DISCONNECT =====
@socketio.on('disconnect')
def handle_disconnect():
    sid = request.sid
    if sid in online_users:
        username = online_users[sid]
        online_users.pop(sid, None)
        user_sids.pop(username, None)
        active_users.pop(username, None)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {username} disconnected")
        broadcast_users()
        if user_sids:  # Only rotate if there are still online users
            rotate_group_key()  # Member left → rotate for forward secrecy

# ===== TYPING INDICATOR =====
@socketio.on('typing')
def handle_typing(data):
    sender = online_users.get(request.sid)
    if not sender:
        return
    receiver = data.get('to')
    if receiver and receiver in user_sids:
        emit('typing', {'from': sender}, room=user_sids[receiver])

# ===== GET LAN IP =====
def get_lan_ip():
    """Get the machine's LAN IP address."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

if __name__ == '__main__':
    lan_ip = get_lan_ip()
    print("=" * 50)
    print("  SECURE CHAT SERVER")
    print("=" * 50)
    print(f"  Local:   http://127.0.0.1:5000")
    print(f"  Network: http://{lan_ip}:5000")
    print(f"  (Share the Network URL with other PCs on same Wi-Fi)")
    print("=" * 50)
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, allow_unsafe_werkzeug=True)