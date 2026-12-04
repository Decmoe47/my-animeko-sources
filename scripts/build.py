"""Build my Animeko 6.3+ subscription from selected upstream rules."""

import argparse
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

if __package__:
    from .kazumi import convert_rule
else:
    from kazumi import convert_rule


ROOT = Path(__file__).resolve().parents[1]
KAZUMI_BASE = "https://raw.githubusercontent.com/Predidit/KazumiRules/main/"
UPSTREAMS = {
    "creamycake": ("creamycake.json", "https://sub.creamycake.org/v1/css1.json"),
    "majosissi": ("majosissi.json", "https://raw.githubusercontent.com/MajoSissi/animeko-source/main/dist/online.json"),
    "kazumi": ("kazumi-index.json", KAZUMI_BASE + "index.json"),
}


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error


def fetch_json(url):
    request = Request(url, headers={"Accept": "application/json, text/plain", "User-Agent": "my-animeko-sources/1.0"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=20) as response:
                return json.load(response)
        except (OSError, ValueError) as error:
            retryable = (
                isinstance(error, (URLError, TimeoutError))
                and (not isinstance(error, HTTPError) or error.code in {408, 429, 500, 502, 503, 504})
            )
            if attempt == 2 or not retryable:
                raise ValueError(f"{url}: {error}") from error
            time.sleep(2 ** attempt)


def normalize(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def load_source_list(path):
    entries = read_json(path)
    if not isinstance(entries, list) or not entries:
        raise ValueError("筛选名单需要包含至少一个数据源")
    ids = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("筛选名单每一项都应为 JSON 对象")
        source_id = entry.get("id")
        if not isinstance(source_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", source_id):
            raise ValueError(f"筛选名单 id 格式无效：{source_id!r}")
        if source_id in ids:
            raise ValueError(f"筛选名单 id 重复：{source_id}")
        ids.add(source_id)
        upstream = entry.get("upstream")
        if not isinstance(upstream, str) or upstream not in UPSTREAMS:
            raise ValueError(f"{source_id} 的 upstream 无效")
        aliases = entry.get("aliases", [])
        if not isinstance(aliases, list) or any(
            not isinstance(value, str) or not normalize(value) for value in [entry.get("name"), *aliases]
        ):
            raise ValueError(f"{source_id} 的 name 或 aliases 无效")
        if entry.get("match", "exact") not in ("exact", "contains"):
            raise ValueError(f"{source_id} 的 match 需为 exact 或 contains")
        if "channelNames" in entry and (not isinstance(entry["channelNames"], str) or not entry["channelNames"].strip()):
            raise ValueError(f"{source_id} 的 channelNames 需为非空 CSS 字符串")
        if "replace" in entry and not isinstance(entry["replace"], dict):
            raise ValueError(f"{source_id} 的 replace 需为 JSON 对象")
    return entries


def replace_fields(source, replacements):
    result = source.copy()
    for key, value in replacements.items():
        original = source.get(key)
        if isinstance(original, dict) and isinstance(value, dict):
            value = replace_fields(original, value)
        result[key] = value
    return result


def extract_native(payload):
    if not isinstance(payload, dict):
        raise ValueError("Animeko 订阅应为 JSON 对象")
    if "mediaSources" in payload:
        return payload["mediaSources"]
    legacy = payload.get("exportedMediaSourceDataList")
    if isinstance(legacy, dict):
        return legacy.get("mediaSources")
    raise ValueError("订阅中没有 mediaSources")


def catalog(items, upstream):
    if not isinstance(items, list):
        raise ValueError(f"{upstream} 的数据源列表无效")
    native = upstream != "kazumi"
    candidates = []
    for item in items:
        args = item.get("arguments") if native and isinstance(item, dict) else item
        source_name = args.get("name") if isinstance(args, dict) else None
        if not isinstance(source_name, str) or not normalize(source_name):
            continue
        candidates.append((source_name, item))
    return candidates


def select_source(entry, candidates):
    names = {normalize(alias) for alias in [entry["name"], *entry.get("aliases", [])]}
    matches = [candidate for candidate in candidates if candidate[1].get("id") == entry["id"]]
    if not matches:
        matches = [candidate for candidate in candidates if normalize(candidate[0]) in names]
    if not matches and entry.get("match") == "contains":
        matches = [candidate for candidate in candidates if any(alias in normalize(candidate[0]) for alias in names)]
    if not matches:
        raise ValueError("未找到数据源。使用了这些名称：" + "、".join([entry["name"], *entry.get("aliases", [])]))
    if len(matches) > 1:
        raise ValueError("匹配到多个数据源：" + "、".join(name for name, _ in matches))
    return matches[0]


def build_subscription(entries, get_json):
    catalogs = {}
    selected = set()
    sources = []
    for entry in entries:
        upstream = entry["upstream"]
        label = entry["name"]
        try:
            if upstream not in catalogs:
                file_name, url = UPSTREAMS[upstream]
                payload = get_json(file_name, url)
                items = payload if upstream == "kazumi" else extract_native(payload)
                catalogs[upstream] = catalog(items, upstream)

            source_name, item = select_source(entry, catalogs[upstream])
            identity = (upstream, id(item))
            if identity in selected:
                raise ValueError(f"上游条目 {source_name} 已被另一项选中")
            selected.add(identity)

            if upstream == "kazumi":
                if any(separator in source_name for separator in ("/", "\\")):
                    raise ValueError(f"索引含有无效的规则文件名：{source_name}")
                file_name = quote(source_name, safe="") + ".json"
                rule = get_json(source_name + ".json", KAZUMI_BASE + file_name)
                if normalize(rule["name"]) != normalize(source_name):
                    raise ValueError(f"规则名称与索引不一致：{rule['name']}")
                source = convert_rule(rule, entry)
                source_info = f"Kazumi {rule['version']}"
            else:
                if not isinstance(item.get("factoryId"), str) or type(item.get("version")) is not int:
                    raise ValueError("上游条目缺少 factoryId 或 version")
                source = {**item, "id": entry["id"]}
                source_info = source["factoryId"]
            if replacements := entry.get("replace"):
                source = replace_fields(source, replacements)
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            raise ValueError(f"{upstream} / {label}: {error}") from error

        sources.append(source)
        print(f"  {upstream} / {source_name} → {label} ({source_info})")
    return {"schemaVersion": 2, "mediaSources": sources}


def write_subscription(path, payload):
    content = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    if path.is_file() and path.read_bytes() == content:
        print(f"订阅内容没有变化（{len(payload['mediaSources'])} 个源）")
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    print(f"已生成 {path}（{len(payload['mediaSources'])} 个源）")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", dest="list_path", type=Path, default=ROOT / "sources" / "my-list.json", help="筛选名单路径")
    parser.add_argument("--output", type=Path, default=ROOT / "subscription.json", help="输出路径")
    parser.add_argument("--input-dir", type=Path, help="从本地目录读取上游 JSON，用于离线构建和复现")
    args = parser.parse_args()

    def get_json(file_name, url):
        if args.input_dir is not None:
            return read_json(args.input_dir / file_name)
        return fetch_json(url)

    try:
        entries = load_source_list(args.list_path)
        write_subscription(args.output, build_subscription(entries, get_json))
    except (ValueError, OSError) as error:
        print(f"构建失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
