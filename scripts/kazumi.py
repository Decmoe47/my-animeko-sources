"""Translate the supported Kazumi rule fields to Animeko's Selector format."""

import re
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit


EPISODE_NUMBER = r"^\s*(?:第\s*)?(?<ep>\d+(?:\.\d+)?)\s*(?:[话話集期]|$)"
VIDEO_URL = r"(?i)^https?://(?!.*https?://).+(?:\.(?:m3u8|mp4|mkv|webm|flv)(?:$|[?#])|(?:akamaized|bilivideo|bdxiguavod)\b)"
NESTED_URL = r"(?i)^https?://[^?#]+(?:m3u8|vip|xigua\.php)[^?#]*\?"

TAG = r"[A-Za-z][\w-]*|\*"
ATTRIBUTE = r"[A-Za-z_][\w-]*"
QUOTED = r"""(?:"[^"]*"|'[^']*')"""
PREDICATE = re.compile(
    rf"\[(?:(?P<position>[1-9]\d*)|"
    rf"contains\(\s*@(?P<contains>{ATTRIBUTE})\s*,\s*(?P<substring>{QUOTED})\s*\)|"
    rf"@(?P<attribute>{ATTRIBUTE})\s*=\s*(?P<value>{QUOTED}))\]"
)
STEP = re.compile(rf"(?P<axis>//?)(?P<tag>{TAG})")
JSON_PATH = re.compile(r"""(?:\.[A-Za-z_][\w-]*|\['[^'\\]+'\]|\["[^"\\]+"\]|\[\d+\]|\[\*\])+""")


def http_url(value, field):
    parsed = urlsplit(value) if isinstance(value, str) else None
    if parsed is None or parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"{field} 需要 HTTP(S) URL")
    return value


def css_string(value):
    value = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\a ").replace("\r", "\\d ")
    return f'"{value}"'


def xpath_to_css(xpath):
    """Translate child/descendant steps, tag positions and simple attributes."""
    if not isinstance(xpath, str):
        raise ValueError("缺少 XPath")
    path = xpath.strip().removeprefix(".")
    parts = []
    cursor = 0
    while cursor < len(path):
        step = STEP.match(path, cursor)
        if step is None:
            raise ValueError(f"暂未支持的 XPath：{xpath}")
        tag = step["tag"]
        selector = tag
        cursor = step.end()
        has_filter = False
        while predicate := PREDICATE.match(path, cursor):
            if position := predicate["position"]:
                if has_filter or tag == "*":
                    raise ValueError(f"暂未支持的 XPath 位置条件：{xpath}")
                selector += f":nth-of-type({position})"
            elif attribute := predicate["contains"]:
                selector += f'[{attribute}*={css_string(predicate["substring"][1:-1])}]'
            else:
                selector += f'[{predicate["attribute"]}={css_string(predicate["value"][1:-1])}]'
            has_filter = True
            cursor = predicate.end()
        parts.append((step["axis"], selector))
    if not parts:
        raise ValueError("缺少 XPath")
    return parts


def css_path(steps, *, within=None):
    result = within or ""
    for axis, selector in steps:
        if result:
            result += " > " if axis == "/" else " "
        elif axis == "/":
            raise ValueError("暂未支持从文档根开始的 XPath")
        result += selector
    return result


def final_anchor(steps, field):
    if not re.match(r"^a(?:$|[:\[])", steps[-1][1], re.I):
        raise ValueError(f"{field} 必须选取含 href 的 a 元素")
    return steps


def json_path_join(list_path, field_path):
    if not isinstance(list_path, str) or not list_path.startswith("$"):
        raise ValueError(f"缺少 JSONPath 列表路径：{list_path!r}")
    rows = list_path[1:]
    if isinstance(field_path, str) and field_path.startswith("$"):
        field_path = field_path[1:]
    if (rows and not JSON_PATH.fullmatch(rows)) or not isinstance(field_path, str) or not JSON_PATH.fullmatch(field_path):
        raise ValueError("暂未支持该 JSONPath，请使用字段、数组下标或 [*]")
    if not rows.endswith("[*]"):
        rows += "[*]"
    return "$" + rows + field_path


def convert_api_search(config, base):
    request = config["request"]
    if request.get("method", "GET").upper() != "GET" or any(
        request.get(key) for key in ("headers", "body", "useCookies")
    ):
        raise ValueError("Animeko Selector 仅能接收此处的无额外请求头 GET 搜索")
    endpoint = urlsplit(http_url(urljoin(base, request["url"]), "searchApiConfig.request.url"))
    overrides = request.get("query") or {}
    params = [(key, value) for key, value in parse_qsl(endpoint.query, keep_blank_values=True) if key not in overrides]
    params.extend(overrides.items())

    # Quote the query values, retaining the keyword placeholder for Animeko.
    query = urlencode(params, quote_via=quote)
    url = urlunsplit(endpoint._replace(query=query)).replace("%40keyword", "{keyword}").replace("@keyword", "{keyword}")
    selector = {
        "selectNames": json_path_join(config["listPath"], config["namePath"]),
        "selectLinks": json_path_join(config["listPath"], config["sourcePath"]),
    }
    if template := config.get("sourceTemplate"):
        if "@source" not in template:
            raise ValueError("sourceTemplate 缺少 @source")
        selector["linkTemplate"] = template.replace("@source", "{value}")
    return {
        "searchUrl": url,
        "subjectFormatId": "json-path-indexed",
        "selectorSubjectFormatJsonPathIndexed": selector,
    }


def convert_html_search(rule, base):
    if rule.get("usePost"):
        raise ValueError("Animeko Selector 无法执行 Kazumi 的 POST 搜索")
    rows = css_path(xpath_to_css(rule.get("searchList")))
    names = xpath_to_css(rule.get("searchName"))
    links = final_anchor(xpath_to_css(rule.get("searchResult")), "searchResult")
    url = http_url(urljoin(base, rule["searchURL"]).replace("@keyword", "{keyword}"), "searchURL")
    if names == links:
        return {
            "searchUrl": url,
            "subjectFormatId": "a",
            "selectorSubjectFormatA": {"selectLists": css_path(links, within=rows)},
        }
    return {
        "searchUrl": url,
        "subjectFormatId": "indexed",
        "selectorSubjectFormatIndexed": {
            "selectNames": css_path(names, within=rows),
            "selectLinks": css_path(links, within=rows),
        },
    }


def convert_chapters(rule, channel_names):
    if rule.get("chapterMode", "xpath") != "xpath":
        raise ValueError("暂未支持 Kazumi 的 API 剧集规则")
    roads = css_path(xpath_to_css(rule.get("chapterRoads")))
    result = rule.get("chapterResult")
    # DM84 1.5: every sibling branch is already covered by //li/a.
    if result == (
        "//a[text()='1']/parent::li/a | "
        "//a[text()='1']/parent::li/following-sibling::li/a | "
        "//a[text()='1']/parent::li/preceding-sibling::li/a | //li/a"
    ):
        result = "//li/a"
    episodes = final_anchor(xpath_to_css(result), "chapterResult")
    if rule.get("muliSources", True):
        if not channel_names:
            raise ValueError("多线路源需要在筛选名单填写 Animeko 的 channelNames 选择器")
        if episodes[0][0] == "/":
            raise ValueError("多线路的 chapterResult 应从 // 或 .// 开始")
        return {
            "channelFormatId": "index-grouped",
            "selectorChannelFormatFlattened": {
                "selectChannelNames": channel_names,
                "matchChannelName": "",
                "selectEpisodeLists": roads,
                "selectEpisodesFromList": css_path(episodes),
                "matchEpisodeSortFromName": EPISODE_NUMBER,
            },
        }
    return {
        "channelFormatId": "no-channel",
        "selectorChannelFormatNoChannel": {
            "selectEpisodes": css_path(episodes, within=roads),
            "matchEpisodeSortFromName": EPISODE_NUMBER,
        },
    }


def convert_rule(rule, entry):
    base = http_url(rule.get("baseURL"), "baseURL")
    if not rule.get("useWebview", True) or rule.get("useLegacyParser"):
        raise ValueError("此规则要求 Animeko Selector 不支持的播放解析方式")
    if (rule.get("antiCrawlerConfig") or {}).get("enabled"):
        raise ValueError("此规则启用了 Kazumi 的验证码配置，需单独适配")

    mode = rule.get("searchMode", "xpath")
    if mode == "api":
        search = convert_api_search(rule["searchApiConfig"], base)
    elif mode == "xpath":
        search = convert_html_search(rule, base)
    else:
        raise ValueError(f"暂未支持的 searchMode：{mode}")
    if "{keyword}" not in search["searchUrl"]:
        raise ValueError("搜索 URL 缺少 @keyword")

    user_agent = rule.get("userAgent") or ""
    referer = rule.get("referer") or ""
    config = {
        **search,
        **convert_chapters(rule, entry.get("channelNames")),
        "rawBaseUrl": base,
        "userAgent": user_agent,
        "matchVideo": {
            "enableNestedUrl": True,
            "matchNestedUrl": NESTED_URL,
            "matchVideoUrl": VIDEO_URL,
            "cookies": "",
            "addHeadersToVideo": {"userAgent": user_agent, "referer": referer},
        },
    }
    source = {
        "id": entry["id"],
        "factoryId": "web-selector",
        "version": 2,
        "arguments": {
            "name": entry["name"],
            "description": f"KazumiRules / {rule['name']} · {base}",
            "iconUrl": urljoin(base, rule.get("iconUrl") or "/favicon.ico"),
            "searchConfig": config,
        },
    }
    if rule.get("adBlocker"):
        source["tags"] = ["hls-ads"]
    return source
