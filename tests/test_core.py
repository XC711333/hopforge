import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hopforge.core import ChainSpec, apply_full, apply_verge_merge, validate

BASE = {
    "mixed-port": 7890,
    "proxies": [
        {"name": "HK-01", "type": "ss", "server": "hk.example.com", "port": 8388},
        {"name": "JP-01", "type": "ss", "server": "jp.example.com", "port": 8388},
        {"name": "US-01", "type": "trojan", "server": "us.example.com", "port": 443},
    ],
    "proxy-groups": [{"name": "Proxy", "type": "select", "proxies": ["HK-01", "JP-01"]}],
    "rules": ["MATCH,Proxy"],
}
EXIT = [{"name": "MyExit", "type": "socks5", "server": "exit.example.com", "port": 1080}]


class BuildTest(unittest.TestCase):
    def test_full_wires_exit_through_transit_group(self):
        out = apply_full(BASE, ChainSpec(EXIT, transit_filter="^(HK|JP)-"))
        exit_node = next(p for p in out["proxies"] if p["name"] == "MyExit")
        self.assertEqual(exit_node["dialer-proxy"], "HopForge-Transit")
        transit = next(g for g in out["proxy-groups"] if g["name"] == "HopForge-Transit")
        self.assertEqual(transit["proxies"], ["HK-01", "JP-01"])
        self.assertEqual(validate(out), [])

    def test_idempotent_rerun(self):
        once = apply_full(BASE, ChainSpec(EXIT, route_domains=["example.org"]))
        twice = apply_full(once, ChainSpec(EXIT, route_domains=["example.org"]))
        self.assertEqual(once, twice)

    def test_route_domains_prepended_before_match(self):
        out = apply_full(BASE, ChainSpec(EXIT, route_domains=["claude.ai"]))
        self.assertEqual(out["rules"][0], "DOMAIN-SUFFIX,claude.ai,HopForge-Exit")
        self.assertEqual(out["rules"][-1], "MATCH,Proxy")

    def test_verge_merge_snippet_shape(self):
        snippet = apply_verge_merge(BASE, ChainSpec(EXIT, transit_names=["HK-01"]))
        self.assertEqual(snippet["prepend-proxies"][0]["dialer-proxy"], "HopForge-Transit")
        self.assertEqual(
            [g["name"] for g in snippet["prepend-proxy-groups"]],
            ["HopForge-Transit", "HopForge-Exit"],
        )

    def test_unknown_transit_name_rejected(self):
        with self.assertRaises(ValueError):
            apply_full(BASE, ChainSpec(EXIT, transit_names=["NOPE"]))

    def test_base_config_not_mutated(self):
        before = copy.deepcopy(BASE)
        apply_full(BASE, ChainSpec(EXIT))
        self.assertEqual(BASE, before)


class ValidateTest(unittest.TestCase):
    def test_missing_dialer_target(self):
        cfg = {"proxies": [{"name": "A", "type": "ss", "dialer-proxy": "Ghost"}]}
        self.assertTrue(any("missing" in str(i) for i in validate(cfg)))

    def test_cycle_detected(self):
        cfg = {
            "proxies": [
                {"name": "A", "type": "ss", "dialer-proxy": "B"},
                {"name": "B", "type": "ss", "dialer-proxy": "A"},
            ]
        }
        self.assertTrue(any("cycle" in str(i) for i in validate(cfg)))

    def test_udp_exit_warns(self):
        cfg = {
            "proxies": [
                {"name": "T", "type": "ss"},
                {"name": "E", "type": "hysteria2", "dialer-proxy": "T"},
            ]
        }
        issues = validate(cfg)
        self.assertTrue(any(i.level == "warning" and "UDP" in i.message for i in issues))

    def test_rules_after_match_warn(self):
        cfg = {"rules": ["MATCH,DIRECT", "DOMAIN-SUFFIX,example.com,DIRECT"]}
        self.assertTrue(any("MATCH" in str(i) for i in validate(cfg)))


if __name__ == "__main__":
    unittest.main()
