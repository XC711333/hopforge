# Contributing

Issues and PRs welcome. Good first contributions:

- A validation rule for a config mistake you actually hit (include a minimal
  failing YAML).
- Output formats for other clients that support chained proxies
  (Surge `underlying-proxy`, Shadowrocket chain, sing-box `detour`).
- Transit selection strategies (by protocol, by UDP support, exclude regex).

Please run the tests before submitting:

```bash
python -m unittest discover -s tests -v
```

Never include real subscription URLs, node credentials, or server addresses
in issues, tests, or examples — use `example.com` placeholders.
