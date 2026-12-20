"""在有原图的本机执行 python -m deploy.sync_images，显式传 --upload 才连接 OSS。"""
import argparse
import json
import os
from pathlib import Path
import sys

from app.server.images import WIDTHS, object_key


BUILD = Path(__file__).resolve().parents[1] / "build"


def inventory(build):
    manifest = json.loads((build / "images.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, list) or not manifest:
        raise ValueError("图片清单应为非空列表")
    files = {}
    for row in manifest:
        digest = row.get("sha256") if isinstance(row, dict) else None
        if not isinstance(digest, str):
            raise ValueError("图片清单缺少 SHA-256")
        for width in WIDTHS:
            key = object_key(width, digest)
            path = build / key
            # 永远不使用清单里的原图路径，也不追随指向构建目录外的链接。
            if path.resolve() != build.resolve() / key or not path.is_file():
                raise ValueError(f"缺少常规文件 {key}，请重新编译")
            with path.open("rb") as stream:
                header = stream.read(12)
            if (header[:4] != b"RIFF" or header[8:] != b"WEBP"
                    or int.from_bytes(header[4:8], "little") + 8 != path.stat().st_size):
                raise ValueError(f"WebP 文件异常 {key}")
            files[key] = path
    return files


def upload(files, client, bucket, sdk):
    request = sdk.ListObjectsV2Request(bucket=bucket, prefix="images/")
    existing = set()
    for page in client.list_objects_v2_paginator().iter_page(request):
        for obj in page.contents or ():
            if obj.key in files:
                if obj.size != files[obj.key].stat().st_size:
                    raise ValueError(f"远端同名文件大小不同，停止同步：{obj.key}")
                existing.add(obj.key)
    for key, path in files.items():
        if key not in existing:
            client.put_object(sdk.PutObjectRequest(
                bucket=bucket, key=key, body=path.read_bytes(),
                content_type="image/webp", forbid_overwrite=True,
                cache_control="public, max-age=31536000, immutable"))
    return len(files) - len(existing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true", help="上传到 OSS_BUCKET，默认只检查本地文件")
    args = parser.parse_args()
    try:
        files = inventory(BUILD)
        print(f"本机检查通过，共 {len(files)} 个 WebP 文件")
        if not args.upload:
            return 0
        bucket = os.getenv("OSS_BUCKET")
        if not bucket or not os.getenv("OSS_ACCESS_KEY_ID") or not os.getenv("OSS_ACCESS_KEY_SECRET"):
            raise ValueError("上传需要 OSS_BUCKET、OSS_ACCESS_KEY_ID 和 OSS_ACCESS_KEY_SECRET")
        import alibabacloud_oss_v2 as oss
        config = oss.config.load_default()
        config.region = "ap-southeast-1"
        config.credentials_provider = oss.credentials.EnvironmentVariableCredentialsProvider()
        count = upload(files, oss.Client(config), bucket, oss)
        print(f"已上传 {count} 个，跳过 {len(files) - count} 个")
        return 0
    except ImportError:
        print("请先安装 alibabacloud-oss-v2", file=sys.stderr)
    except (OSError, ValueError) as exc:
        print(f"同步失败：{exc}", file=sys.stderr)
    except Exception as exc:
        # SDK 异常正文可能附带请求头或签名。
        print(f"OSS 同步失败（{type(exc).__name__}），检查权限与网络后重试", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
