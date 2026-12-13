import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts.build import KAZUMI_BASE, build_subscription, load_source_list, select_source
from scripts.kazumi import convert_chapters, convert_rule, css_path, json_path_join, xpath_to_css


class SubscriptionTests(unittest.TestCase):
    def test_native_entries_are_preserved_and_unselected_variants_are_excluded(self):
        entry = {"upstream": "majosissi", "id": "fengche", "name": "风车动漫"}
        wanted = {
            "factoryId": "web-selector",
            "version": 2,
            "tags": ["hls-ads"],
            "arguments": {"name": "风车 动漫", "iconUrl": "https://example.org/icon", "searchConfig": {"other": [1, 2]}},
        }
        decoy = {"arguments": {"name": "风车动漫2"}}
        payload = {"exportedMediaSourceDataList": {"mediaSources": [wanted, decoy]}}
        with contextlib.redirect_stdout(io.StringIO()):
            output = build_subscription([entry], lambda _, url: payload)
        self.assertEqual(output, {"schemaVersion": 2, "mediaSources": [{**wanted, "id": "fengche"}]})

    def test_replace_overrides_nested_fields_without_mutating_upstream(self):
        item = {
            "factoryId": "web-selector",
            "version": 2,
            "tags": ["old", "extra"],
            "arguments": {
                "name": "MiFun",
                "searchConfig": {
                    "searchUrl": "https://example.org/?wd={keyword}",
                    "matchVideo": {"matchVideoUrl": "old", "cookies": "quality=1080"},
                },
            },
        }
        entry = {
            "upstream": "majosissi",
            "id": "mifun",
            "name": "MiFun",
            "replace": {
                "tags": ["new"],
                "arguments": {"searchConfig": {"matchVideo": {"matchVideoUrl": "new", "enableNestedUrl": False}}},
            },
        }
        original = deepcopy(item)
        with contextlib.redirect_stdout(io.StringIO()):
            output = build_subscription([entry], lambda *_: {"mediaSources": [item]})["mediaSources"][0]
        expected = deepcopy(original)
        expected["id"] = "mifun"
        expected["tags"] = ["new"]
        expected["arguments"]["searchConfig"]["matchVideo"].update(matchVideoUrl="new", enableNestedUrl=False)
        self.assertEqual(output, expected)
        self.assertEqual(item, original)

    def test_source_list_requires_replace_to_be_an_object(self):
        entry = {"upstream": "majosissi", "id": "mifun", "name": "MiFun", "replace": []}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "my-list.json"
            path.write_text(json.dumps([entry]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "mifun.*replace"):
                load_source_list(path)

    def test_ambiguous_partial_match_is_reported(self):
        entry = {"id": "fengche", "name": "风车动漫", "match": "contains"}
        with self.assertRaisesRegex(ValueError, "多个"):
            select_source(entry, [("风车动漫1", {}), ("风车动漫2", {})])

    def test_kazumi_rule_changes_flow_into_the_built_subscription(self):
        entry = {
            "upstream": "kazumi",
            "id": "example-kazumi",
            "name": "示例",
            "aliases": ["example"],
            "channelNames": ".routes > a",
            "replace": {"arguments": {"searchConfig": {"matchVideo": {"matchVideoUrl": "custom"}}}},
        }
        rule = {
            "name": "example",
            "version": "1.0",
            "baseURL": "https://example.org/",
            "searchMode": "api",
            "searchApiConfig": {
                "request": {"url": "/search", "query": {"text": "@keyword", "limit": 10}},
                "listPath": "$.results[*]",
                "namePath": "$.title",
                "sourcePath": "$.id",
                "sourceTemplate": "/detail/@source",
            },
            "chapterRoads": ".//div[contains(@class, 'episodes')]",
            "chapterResult": ".//a[contains(@href, '/watch/')]",
        }
        calls = []

        def get_json(file_name, url):
            calls.append(url)
            return [{"name": "example"}] if file_name == "kazumi-index.json" else rule

        with contextlib.redirect_stdout(io.StringIO()):
            initial = build_subscription([entry], get_json)["mediaSources"][0]
            rule["searchApiConfig"]["request"]["query"]["limit"] = 25
            rule["searchApiConfig"]["sourceTemplate"] = "/show/@source.html"
            rule["chapterRoads"] = "//ul[@class='new-episodes']"
            updated = build_subscription([entry], get_json)["mediaSources"][0]
        self.assertEqual(calls, [KAZUMI_BASE + path for path in ["index.json", "example.json"] * 2])
        self.assertEqual(initial["id"], updated["id"])
        config = updated["arguments"]["searchConfig"]
        self.assertEqual(config["searchUrl"], "https://example.org/search?text={keyword}&limit=25")
        self.assertEqual(config["selectorSubjectFormatJsonPathIndexed"], {
            "selectNames": "$.results[*].title",
            "selectLinks": "$.results[*].id",
            "linkTemplate": "/show/{value}.html",
        })
        self.assertEqual(config["selectorChannelFormatFlattened"]["selectEpisodeLists"], 'ul[class="new-episodes"]')
        self.assertEqual(config["matchVideo"]["matchVideoUrl"], "custom")
        self.assertNotEqual(initial["arguments"]["searchConfig"], config)

    def test_html_rule_converts_node_positions_and_search_url(self):
        rule = {
            "name": "other",
            "baseURL": "https://example.org",
            "searchURL": "/search?wd=@keyword",
            "searchList": "//div/div[3]/ul/li",
            "searchName": "//div/a[2]",
            "searchResult": "//div/a[2]",
            "chapterRoads": "//ul[@id='episodes']",
            "chapterResult": ".//li/a",
            "muliSources": False,
        }
        result = convert_rule(rule, {"id": "other", "name": "Other"})
        config = result["arguments"]["searchConfig"]
        self.assertEqual(config["searchUrl"], "https://example.org/search?wd={keyword}")
        self.assertEqual(config["selectorSubjectFormatA"]["selectLists"], "div > div:nth-of-type(3) > ul > li div > a:nth-of-type(2)")
        self.assertEqual(config["selectorChannelFormatNoChannel"]["selectEpisodes"], 'ul[id="episodes"] li > a')

    def test_dm84_union_requires_covering_branch(self):
        branches = [
            "//a[text()='1']/parent::li/a",
            "//a[text()='1']/parent::li/following-sibling::li/a",
            "//a[text()='1']/parent::li/preceding-sibling::li/a",
            "//li/a",
        ]
        rule = {"chapterRoads": "//div[@id='play_list']/ul", "chapterResult": " | ".join(branches)}
        config = convert_chapters(rule, "ul.play_from li")["selectorChannelFormatFlattened"]
        self.assertEqual(config["selectEpisodeLists"], 'div[id="play_list"] > ul')
        self.assertEqual(config["selectEpisodesFromList"], "li > a")
        rule["chapterResult"] = " | ".join(branches[:-1])
        with self.assertRaisesRegex(ValueError, "XPath"):
            convert_chapters(rule, "ul.play_from li")

    def test_json_array_at_bracket_property(self):
        self.assertEqual(json_path_join("$['results']", "$.title"), "$['results'][*].title")

    def test_unsupported_xpath_does_not_get_silently_changed(self):
        with self.assertRaisesRegex(ValueError, "XPath"):
            css_path(xpath_to_css("//ul[count(li) > 0]//a"))


if __name__ == "__main__":
    unittest.main()
