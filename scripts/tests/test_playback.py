"""Offline regression checks for the generated Web Selector subscription."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


# Use Java's named groups and find semantics. This does not exercise Kotlin/Native.
MATCHER = r"""
import java.io.*;
import java.util.regex.*;
class MatcherCheck {
    public static void main(String[] args) throws IOException {
        var input = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = input.readLine()) != null;) {
            String[] parts = line.split("\t");
            String url = parts[2];
            if (Pattern.compile(parts[0]).matcher(url).find()) {
                System.out.println("nested");
                continue;
            }
            var match = Pattern.compile(parts[1]).matcher(url);
            String result = "skip";
            if (match.find()) {
                result = url;
                try {
                    if (match.group("v") != null) result = match.group("v");
                } catch (IllegalArgumentException noNamedGroup) {
                    // No v group. Animeko keeps the original URL.
                }
            }
            System.out.println(result);
        }
    }
}
"""


@unittest.skipUnless(shutil.which("java"), "requires a JDK")
class PlaybackTests(unittest.TestCase):
    def test_generated_matchers(self):
        path = Path(__file__).resolve().parents[2] / "subscription.json"
        configs = {
            source["id"]: source["arguments"]["searchConfig"]["matchVideo"]
            for source in json.loads(path.read_bytes())["mediaSources"]
            if source["factoryId"] == "web-selector"
        }
        cases = []
        for source in configs:
            cases.append((source, "https://example.org/episode.html", "skip"))
        for source, host in [
            ("fanqie-dongman", "v3.tlkqc.com"),
            ("fanqie-dongman", "v6.tlkqc.com"),
            ("fanqie-dongman", "hn.bfvvs.com"),
            ("fanqie-dongman", "play.subokk.com"),
            ("fanqie-dongman", "cdn.wujinwsym3u8.com"),
            ("zhuiju-yingyuan", "vip.lz-cdn14.com"),
            ("wedm", "vip.dytt-hot.com"),
            ("wedm", "vip.ffzy-plays.com"),
            ("kazumi-dm84", "cdn.example.org"),
        ]:
            base = f"https://{host}/"
            url = base + "index.m3u8?a=1&b=2"
            cases.extend([(source, url, url), (source, base + "part.ts?hash=1", "skip")])
        for source, player, host in [
            ("fanqie-dongman", "player.example.top", "play.xluuss.com"),
            ("fengche-dongman", "bfbf123.xyz", "bfikuncdn.com"),
        ]:
            url = f"https://{host}/index.m3u8?a=1&b=2"
            cases.append((source, f"https://{player}/?url={url}", url))
        cases.append(("kazumi-dm84", "https://example.org/vip.php?id=42", "nested"))
        rows = []
        for source, url, _ in cases:
            config = configs[source]
            nested = config["matchNestedUrl"] if config.get("enableNestedUrl", True) else "(?!)"
            rows.append("\t".join([nested, config["matchVideoUrl"], url]))
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / "MatcherCheck.java"
            program.write_text(MATCHER, encoding="utf-8")
            result = subprocess.run(
                ["java", str(program)], input="\n".join(rows), text=True,
                stdout=subprocess.PIPE, check=True, timeout=30,
            )
        for (source, url, expected), actual in zip(cases, result.stdout.splitlines(), strict=True):
            with self.subTest(source=source, url=url):
                self.assertEqual(actual, expected)
