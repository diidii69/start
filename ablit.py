#!/usr/bin/env python3
"""Prosty klient API abliteration.ai (zgodne z OpenAI /v1/chat/completions).

Uzycie:
  python3 ablit.py models                      # lista modeli i cen
  python3 ablit.py ask "Twoje pytanie"         # jedno pytanie
  python3 ablit.py ask -m abliterated-model-large -s "Jestes ekspertem" "pytanie"
  python3 ablit.py chat                        # rozmowa w terminalu (exit = koniec)

Klucz API: zmienna srodowiskowa ABLITERATION_API_KEY.
Po kazdej odpowiedzi skrypt wypisuje zuzycie tokenow i szacowany koszt w USD.
"""
import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.request

BASE_URL = os.environ.get("ABLITERATION_BASE_URL", "https://api.abliteration.ai/v1")
DEFAULT_MODEL = "abliterated-model"
_pricing_cache = {}


def _ssl_context():
    cafile = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    return ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()


def _request(method, path, payload=None):
    key = os.environ.get("ABLITERATION_API_KEY", "")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300, context=_ssl_context()) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        sys.exit(f"Blad API {e.code}: {e.read().decode(errors='replace')[:500]}")
    except urllib.error.URLError as e:
        sys.exit(f"Blad polaczenia: {e.reason}")


def list_models():
    models = _request("GET", "/models")["data"]
    for m in models:
        p = m.get("pricing", {})
        _pricing_cache[m["id"]] = p
    return models


def cost_usd(model, usage):
    if not _pricing_cache:
        list_models()
    p = _pricing_cache.get(model, {})
    return (usage.get("prompt_tokens", 0) * float(p.get("prompt", 0))
            + usage.get("completion_tokens", 0) * float(p.get("completion", 0)))


def complete(messages, model, temperature, max_tokens):
    payload = {"model": model, "messages": messages, "temperature": temperature}
    if max_tokens:
        payload["max_tokens"] = max_tokens
    resp = _request("POST", "/chat/completions", payload)
    msg = resp["choices"][0]["message"]
    usage = resp.get("usage", {})
    return msg.get("content") or "", msg.get("reasoning"), usage, resp["choices"][0].get("finish_reason")


def print_usage(model, usage, finish):
    c = cost_usd(model, usage)
    note = " (ucieto: limit max_tokens)" if finish == "length" else ""
    print(f"\n[{model} | wej. {usage.get('prompt_tokens', 0)} / wyj. "
          f"{usage.get('completion_tokens', 0)} tok. | ~${c:.6f}]{note}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description="Klient API abliteration.ai")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("models", help="lista modeli i cen")
    for name in ("ask", "chat"):
        p = sub.add_parser(name)
        p.add_argument("-m", "--model", default=DEFAULT_MODEL)
        p.add_argument("-s", "--system", help="prompt systemowy")
        p.add_argument("-t", "--temperature", type=float, default=0.7)
        p.add_argument("--max-tokens", type=int, default=0, help="0 = bez limitu")
        p.add_argument("--show-reasoning", action="store_true", help="pokaz tok rozumowania")
        if name == "ask":
            p.add_argument("prompt", nargs="+")
    a = ap.parse_args()

    if a.cmd == "models":
        for m in list_models():
            p = m.get("pricing", {})
            print(f"{m['id']:28} wej. ${float(p.get('prompt', 0)) * 1e6:.2f}/1M  "
                  f"wyj. ${float(p.get('completion', 0)) * 1e6:.2f}/1M  "
                  f"kontekst {m.get('context_length', '?')}")
        return

    messages = [{"role": "system", "content": a.system}] if a.system else []

    def turn(text):
        messages.append({"role": "user", "content": text})
        content, reasoning, usage, finish = complete(messages, a.model, a.temperature, a.max_tokens)
        if a.show_reasoning and reasoning:
            print(f"--- rozumowanie ---\n{reasoning}\n-------------------")
        print(content)
        print_usage(a.model, usage, finish)
        messages.append({"role": "assistant", "content": content})

    if a.cmd == "ask":
        turn(" ".join(a.prompt))
        return

    print(f"Czat z {a.model}. Wpisz 'exit' aby zakonczyc.")
    while True:
        try:
            text = input("\nTy> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in ("exit", "quit", "koniec"):
            break
        if text:
            turn(text)


if __name__ == "__main__":
    main()
