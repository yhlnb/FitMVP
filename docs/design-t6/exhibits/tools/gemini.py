"""Nano Banana helper: reads GEMINI_API_KEY from FitMVP/.env, never prints it."""
import base64, json, sys, urllib.request, urllib.error
from pathlib import Path

ENV = Path(__file__).resolve().parents[4] / ".env"
API = "https://generativelanguage.googleapis.com/v1beta"

def key():
    for line in ENV.read_text().splitlines():
        if line.startswith("GEMINI_API_KEY="):
            k = line.split("=", 1)[1].strip()
            if k:
                return k
    sys.exit("GEMINI_API_KEY 为空")

def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"x-goog-api-key": key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read().decode()[:400]}")

def models():
    out = call("GET", "/models?pageSize=200")
    return [m["name"] for m in out.get("models", []) if "image" in m["name"]]

def generate(model, prompt, dest, aspect="3:4"):
    out = call("POST", f"/models/{model}:generateContent", {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect, "imageSize": "2K"}},
    })
    for cand in out.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            data = part.get("inlineData") or part.get("inline_data")
            if data:
                Path(dest).write_bytes(base64.b64decode(data["data"]))
                return dest
    sys.exit("没有返回图片：" + json.dumps(out)[:400])

if __name__ == "__main__":
    if sys.argv[1] == "models":
        print("\n".join(models()))
    else:
        print(generate(sys.argv[2], sys.argv[3], sys.argv[4]))
