"""Upload only decoded images to the author's existing COS bucket."""

import io
import os
import re
import secrets
import warnings
from urllib.parse import urlsplit

from flask import current_app, jsonify, request
from PIL import Image

LIMIT = 10 * 1024 * 1024
FORMATS = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp"}


def put_image(data, suffix):
    cfg = current_app.config
    secret_id = os.environ.get("COS_SECRET_ID")
    secret_key = os.environ.get("COS_SECRET_KEY")
    if not (
        secret_id and secret_key and cfg.get("COS_REGION") and cfg.get("COS_BUCKET")
    ):
        raise RuntimeError("COS 未配置")

    domain = (cfg.get("COS_DOMAIN") or "").rstrip("/")
    parts = urlsplit(domain)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.path
        or "?" in domain
        or "#" in domain
    ):
        raise RuntimeError("COS 公开地址无效")
    prefix = cfg["COS_PREFIX"].strip("/")
    if prefix and not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", prefix):
        raise RuntimeError("COS 目录无效")

    from qcloud_cos import CosConfig, CosS3Client

    client = CosS3Client(
        CosConfig(
            Region=cfg["COS_REGION"],
            SecretId=secret_id,
            SecretKey=secret_key,
            Scheme="https",
        )
    )
    filename = secrets.token_hex(20) + "." + suffix
    key = f"{prefix}/{filename}" if prefix else filename
    client.put_object(
        Bucket=cfg["COS_BUCKET"],
        Body=data,
        Key=key,
        ContentType="image/" + ("jpeg" if suffix == "jpg" else suffix),
    )
    return f"{domain}/{key}"


def upload():
    f = request.files.get("image")
    if not f:
        return jsonify(error="请选择图片"), 400
    data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        return jsonify(error="图片不能超过 10 MB"), 413
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=list(FORMATS)) as image:
                suffix = FORMATS[image.format]
                if (
                    image.width * image.height > 36000000
                    or f.mimetype != Image.MIME[image.format]
                ):
                    raise ValueError()
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                image.load()
    except (
        ValueError,
        OSError,
        SyntaxError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ):
        return jsonify(error="请选择有效的 PNG、JPEG、GIF 或 WebP 图片"), 400
    try:
        url = put_image(data, suffix)
        if not url.startswith("https://") or "?" in url or "#" in url:
            raise ValueError()
        return jsonify(url=url)
    except Exception:
        return jsonify(error="图片未上传，请检查 COS 配置或网络后重试"), 503
