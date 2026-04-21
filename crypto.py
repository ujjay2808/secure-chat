from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes
from Crypto.Hash import SHA256
from Crypto.Util.Padding import pad, unpad
import base64

# ===== AES ENCRYPT =====
def encrypt_message(message, key):
    """Encrypt a plaintext message using AES-CBC with a random IV.
    `key` must be 16 bytes (AES-128).
    Returns a base64 string of IV + ciphertext.
    """
    cipher = AES.new(key, AES.MODE_CBC)
    ciphertext = cipher.encrypt(pad(message.encode('utf-8'), AES.block_size))
    return base64.b64encode(cipher.iv + ciphertext).decode()

# ===== AES DECRYPT =====
def decrypt_message(ciphertext_b64, key):
    """Decrypt a base64-encoded IV+ciphertext using AES-CBC.
    `key` must be the same 16 bytes used for encryption.
    """
    raw = base64.b64decode(ciphertext_b64)
    iv = raw[:16]
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return unpad(cipher.decrypt(raw[16:]), AES.block_size).decode('utf-8')

# ===== PASSWORD HASH =====
def hash_password(password):
    """SHA-256 hash of a password string, returned as hex."""
    return SHA256.new(password.encode('utf-8')).hexdigest()

# ===== MESSAGE INTEGRITY HASH =====
def hash_message(plaintext):
    """SHA-256 hash of a plaintext message for integrity verification."""
    return SHA256.new(plaintext.encode('utf-8')).hexdigest()

# ===== PER-PAIR AES KEY GENERATION =====
def generate_pair_key():
    """Generate a random 16-byte AES-128 key for a user pair."""
    return get_random_bytes(16)