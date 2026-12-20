"""阿里云 CDN 鉴权方式 A。有效时长由 CDN 配置，应用只签发当前时间。"""
import hashlib
import os
import re
from time import time
from uuid import uuid4


WIDTHS = (480, 1200)


def object_key(width, digest):
    if width not in WIDTHS or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("图片档位或 SHA-256 无效")
    return f"images/{width}/{digest}.webp"


def cdn_signer(origin):
    key = os.getenv("CDN_SIGNING_KEY", "")
    if not origin and not key:
        return None
    if not origin.startswith("https://"):
        raise ValueError("CDN 签名需要 HTTPS 的 IMAGE_ORIGIN")
    if not re.fullmatch("[a-zA-Z0-9]{32}", key):
        raise ValueError("CDN_SIGNING_KEY 请使用 32 位随机字母数字串")
    if not os.getenv("ACCESS_PASSPHRASE_HASH"):
        raise ValueError("启用 CDN 签名必须配置 ACCESS_PASSPHRASE_HASH")

    def sign(width, digest):
        path = "/" + object_key(width, digest)
        fields = f"{int(time())}-{uuid4().hex}-0"
        signature = hashlib.md5(f"{path}-{fields}-{key}".encode()).hexdigest()
        return f"{origin}{path}?auth_key={fields}-{signature}"

    return sign
