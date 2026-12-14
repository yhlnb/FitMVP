"""fitcore.frontmatter — 卡片 frontmatter 的 YAML 子集解析器。"""

import re


# ---------- V4 · frontmatter（YAML 子集解析） ----------
#
# 只支持 schema/cards.md 用到的子集：
#   key: 标量 / key: [a, b] / key: {a: b} / key: 后接缩进的映射或「- 」列表；
#   列表项可以是标量，也可以是映射（- to: X 换行缩进写其余键）；# 注释；单双引号。
# 所有标量都按字符串读（year: 2017 → "2017"），null / ~ / 空 → None。

class FrontmatterError(ValueError):
    pass


KEY_RE = re.compile(r"^([^:\s#\[\]{}\"'][^:#]*?)\s*:(?:\s+(.*))?$")


def strip_comment(text):
    out, quote = [], None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or text[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def split_flow(text):
    parts, depth, quote, cur = [], 0, None, ""
    for ch in text:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    return [p.strip() for p in parts]


def parse_scalar(text):
    text = text.strip()
    if text in ("", "null", "~"):
        return None
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    if text.startswith("[") and text.endswith("]"):
        return [parse_scalar(x) for x in split_flow(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        out = {}
        for part in split_flow(text[1:-1]):
            k, sep, v = part.partition(":")
            if not sep:
                raise FrontmatterError(f"无法解析的行内映射：{text}")
            out[k.strip()] = parse_scalar(v)
        return out
    return text


def _parse_block(lines, i, indent):
    if lines[i][1].startswith("- ") or lines[i][1] == "-":
        return _parse_list(lines, i, indent)
    return _parse_map(lines, i, indent)


def _parse_map(lines, i, indent):
    out = {}
    while i < len(lines):
        ind, content, no = lines[i]
        if ind < indent:
            break
        if ind > indent:
            raise FrontmatterError(f"第 {no} 行缩进不对：{content}")
        if content.startswith("- "):
            break
        m = KEY_RE.match(content)
        if not m:
            raise FrontmatterError(f"第 {no} 行不是「键: 值」：{content}")
        key, rest = m.group(1).strip(), (m.group(2) or "").strip()
        if key in out:
            raise FrontmatterError(f"第 {no} 行重复的键：{key}")
        i += 1
        if rest:
            out[key] = parse_scalar(rest)
        elif i < len(lines) and (lines[i][0] > indent or (lines[i][0] == indent and lines[i][1].startswith("- "))):
            out[key], i = _parse_block(lines, i, lines[i][0])
        else:
            out[key] = None
    return out, i


def _parse_list(lines, i, indent):
    out = []
    while i < len(lines):
        ind, content, no = lines[i]
        if ind < indent or not (content.startswith("- ") or content == "-"):
            if ind > indent:
                raise FrontmatterError(f"第 {no} 行缩进不对：{content}")
            break
        if ind > indent:
            raise FrontmatterError(f"第 {no} 行缩进不对：{content}")
        item = content[1:].strip()
        if not item:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
            out.append(val)
        elif KEY_RE.match(item) and not item.startswith(("[", "{", "\"", "'")):
            lines[i] = (indent + 2, item, no)
            val, i = _parse_map(lines, i, indent + 2)
            out.append(val)
        else:
            out.append(parse_scalar(item))
            i += 1
    return out, i


def parse_frontmatter(text):
    """返回 (frontmatter dict 或 None, 正文)。"""
    if not text.startswith("---"):
        return None, text
    raw = text.splitlines()
    end = next((k for k in range(1, len(raw)) if raw[k].strip() == "---"), None)
    if end is None:
        raise FrontmatterError("frontmatter 没有结束的 ---")
    lines = []
    for no in range(1, end):
        line = raw[no].replace("\t", "    ")
        content = strip_comment(line).strip()
        if not content:
            continue
        lines.append((len(line) - len(line.lstrip(" ")), content, no + 1))
    if not lines:
        return {}, "\n".join(raw[end + 1:])
    data, i = _parse_map(lines, 0, lines[0][0])
    if i != len(lines):
        raise FrontmatterError(f"第 {lines[i][2]} 行无法解析：{lines[i][1]}")
    return data, "\n".join(raw[end + 1:])
