import hashlib


def make_token(email: str, secret: str) -> str:
    return hashlib.sha256(f'{email}:{secret}'.encode()).hexdigest()
