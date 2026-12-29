"""Sequential, matched DeepSeek lens benchmark. Start the server separately."""
import argparse
import json
import statistics
import time
import urllib.request

from basalt import APP, ENGINE, KEY, TARGET, VERSION, active, lens_models, output

NAMES = [entry["alias"] for entry in lens_models()]
WORK = {
    "chat": "Explain to a new operator how DNS, DHCP and routing interact when a laptop joins a home network. "
            "Give a worked example, a troubleshooting sequence and common mistakes in about 500 words.",
    "json": "Return only a JSON array with 50 objects describing fictional cloud hosts. Give each a sequential "
            "integer id starting at 1, name node-N, a region chosen from east and west, and a boolean active.",
    "code": "Write a complete Python module implementing an LRU cache with capacity, get, put and stats. "
            "Include type hints, docstrings, ten unittest cases and examples. Output code only.",
}
# Exact answers, no generated code is run.
CHECKS = [
    ("python", "Python 3 prints what? print(sum(i*i for i in range(10) if i%3==1))", "66"),
    ("slice", "Python 3 prints what? print('abcdefghijk'[9:1:-3])", "jgd"),
    ("logic", "Tara finished before Lee. Lee finished after Sam. Sam finished after Tara. "
              "Who was second?", "Sam"),
    ("units", "How many MiB are in 1.75 GiB?", "1792"),
    ("math", "A job lasts 43 minutes. It began at 23:38. Give the end time as HH:MM.", "00:21"),
    ("json", "From 17,3,17,5,3 produce a sorted array of unique values, compact JSON with no spaces.", "[3,5,17]"),
    ("text", "Reverse the order of the words 'red blue grey' and join them with dashes.", "grey-blue-red"),
    ("reason", "A 24-node rack has 3 nodes reserved. Each of the remaining nodes accepts 8 jobs. "
               "After placing 137 jobs, how many more fit?", "31"),
]
TOOL = {"type": "function", "function": {
    "name": "lookup_rack", "description": "Look up a rack by number.",
    "parameters": {"type": "object", "properties": {"rack": {"type": "integer"}}, "required": ["rack"]}}}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(path, body=None):
    req = urllib.request.Request("http://" + TARGET + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + KEY.read_text().strip(), "Content-Type": "application/json"})
    return OPENER.open(req, timeout=180)


def chat(name, prompt, limit, **options):
    body = dict(model=name, messages=[{"role": "user", "content": prompt}],
                max_tokens=limit, temperature=0, seed=42, reasoning_effort="none")
    body.update(options)
    with request("/v1/chat/completions", body) as response:
        result = json.load(response)
    if result["model"] != name:
        raise RuntimeError("Unexpected response model")
    return result["choices"][0]["message"]


def measure(name, prompt, limit):
    body = dict(model=name, messages=[{"role": "user", "content": prompt}], stream=True,
                stream_options={"include_usage": True}, temperature=0, seed=42,
                max_tokens=limit, reasoning_effort="none")
    first = timings = usage = None
    content = []
    start = time.monotonic()
    with request("/v1/chat/completions", body) as response:
        for line in response:
            if line.strip() == b"data: [DONE]":
                break
            if not line.startswith(b"data: "):
                continue
            obj = json.loads(line[6:])
            if obj.get("model") != name:
                raise RuntimeError("Unexpected stream model or error")
            timings = obj.get("timings") or timings
            usage = obj.get("usage") or usage
            for choice in obj["choices"]:
                piece = choice["delta"].get("content")
                if piece:
                    if first is None:
                        first = time.monotonic() - start
                    content.append(piece)
        else:
            raise RuntimeError("Stream did not finish")
    if not (timings and usage and first):
        raise RuntimeError("Incomplete response")
    return {"tokens": usage["completion_tokens"], "prompt": usage["prompt_tokens"],
            "cached": timings["cache_n"], "ttft_s": round(first, 3),
            "tok_s": timings["predicted_per_second"]}, "".join(content).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", action="store_true", help="Run against the ordinary one-model DeepSeek server")
    args = parser.parse_args()
    if not active(ENGINE) or output("systemctl", "show", "-p", "WorkingDirectory", "--value", ENGINE) != str(APP):
        raise SystemExit("Start the managed Basalt service first.")
    description = output("systemctl", "show", "-p", "Description", "--value", ENGINE)
    if not description.startswith(f"Basalt {VERSION} deepseek (split, ") or description.endswith(" with lenses") == args.stock:
        raise SystemExit("Use DeepSeek split mode and match --stock to the running server.")
    with request("/v1/models") as response:
        rows = json.load(response)["data"]
    if args.stock:
        if len(rows) != 1 or "deepseek" not in rows[0]["id"].lower():
            raise SystemExit("Start ordinary DeepSeek first.")
        names = [rows[0]["id"]]
    else:
        expected = {entry["alias"]: entry.get("base") for entry in lens_models()}
        if {row["id"]: row.get("parent") for row in rows} != expected:
            raise SystemExit("Start DeepSeek with --lenses first.")
        names = NAMES
    results = {name: {task: [] for task in WORK} for name in names}
    for name in names:
        measure(name, "Write a detailed introduction to Ethernet.", 96)
    for i in range(3):
        for j, (task, prompt) in enumerate(WORK.items()):
            offset = (i + j) % len(names)
            for name in names[offset:] + names[:offset]:
                item, _ = measure(name, f"Run {i + 1}. " + prompt, 256)
                results[name][task].append(item)
                print(json.dumps(dict(model=name, task=task, trial=i+1, **item)), flush=True)
    records = [f"Record {i:04d} belongs to group {i % 23}.\n" for i in range(1450)]
    records[692] = "Record 0692 has the unique label cobalt-317.\n"
    prompt = "".join(records) + "Give only the unique label of record 0692."
    for name in names:
        long, answer = measure(name, prompt, 32)
        passed = {"recall": answer == "cobalt-317"}
        for label, question, target in CHECKS:
            result = chat(name, question + " Return only the answer without quotes or formatting.", 48)
            passed[label] = (result.get("content") or "").strip() == target
        tool = chat(name, "Use lookup_rack to look up rack 17.", 128, tools=[TOOL])
        calls = tool.get("tool_calls") or []
        try:
            passed["tool"] = (len(calls) == 1 and calls[0]["function"]["name"] == "lookup_rack"
                              and json.loads(calls[0]["function"]["arguments"]) == {"rack": 17})
        except (ValueError, KeyError, TypeError):
            passed["tool"] = False
        medians = {task: statistics.median(x["tok_s"] for x in trials)
                   for task, trials in results[name].items()}
        print(json.dumps(dict(model=name, medians=medians, long=long, checks=passed)), flush=True)


if __name__ == "__main__":
    main()
