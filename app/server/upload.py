"""在 multipart 解析器写入前限制整个请求，避免默认的 1 MiB 临时文件落盘。"""
import base64
from io import BytesIO

from fastapi import HTTPException, Request
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser


MAX_MESSAGE = 1000
MAX_IMAGE = 10 * 1024 * 1024
MAX_BODY = MAX_IMAGE + 128 * 1024
MAX_PIXELS = 40_000_000
MAX_EDGE = 1280


class MemoryParser(MultiPartParser):
    spool_max_size = MAX_BODY + 1


async def bounded_body(request):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY:
            raise HTTPException(413, "图片不能超过 10 MB。")
        yield chunk


def image_url(data):
    formats = ("JPEG", "PNG", "WEBP")
    output = BytesIO()
    try:
        with Image.open(BytesIO(data), formats=formats) as image:
            if image.width * image.height > MAX_PIXELS:
                raise HTTPException(415, "图片尺寸过大")
            image.verify()
        # verify 后必须重新打开。转正后只传像素，不透传定位、拍摄参数或注释。
        with Image.open(BytesIO(data), formats=formats) as image:
            ImageOps.exif_transpose(image, in_place=True)
            if image.mode == "RGB" and not image.has_transparency_data:
                rgb = image
            elif image.has_transparency_data:
                rgba = image if image.mode == "RGBA" else image.convert("RGBA")
                rgb = Image.new("RGB", image.size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                rgb = image.convert("RGB")
            rgb.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
            rgb.info.clear()
            rgb.save(output, "JPEG", quality=85)
    except Image.DecompressionBombError:
        raise HTTPException(415, "图片尺寸过大")
    except (OSError, ValueError, SyntaxError):
        raise HTTPException(415, "请上传有效的 JPG、PNG 或 WebP 图片。")
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")


async def read_chat(request: Request):
    if request.headers.get("content-type", "").split(";")[0].lower() != "multipart/form-data":
        raise HTTPException(415, "请用表单发送消息。")
    parser = MemoryParser(request.headers, bounded_body(request), max_files=1, max_fields=2,
                          max_part_size=64 * 1024)
    try:
        form = await parser.parse()
    except MultiPartException:
        raise HTTPException(400, "消息格式不正确。")
    try:
        message = form.get("message", "")
        cid = form.get("conversation_id", "")
        image = form.get("image")
        if not isinstance(message, str) or not isinstance(cid, str):
            raise HTTPException(400, "消息格式不正确。")
        message = message.strip()
        if len(message) > MAX_MESSAGE:
            raise HTTPException(422, f"需求请控制在 {MAX_MESSAGE} 字以内。")
        if image is None:
            if not message:
                raise HTTPException(422, "请写下穿搭需求或上传一张图片。")
            return cid, message, message
        if not isinstance(image, UploadFile):
            raise HTTPException(415, "请上传图片文件。")
        if image.size > MAX_IMAGE:
            raise HTTPException(413, "图片不能超过 10 MB。")
        url = await run_in_threadpool(image_url, await image.read())
        content = [{"type": "image_url", "image_url": {"url": url}}]
        if message:
            content.insert(0, {"type": "text", "text": message})
        return cid, message, content
    finally:
        await form.close()
