"""从命令行提交资料任务，或接收外部程序输出的 JSONL 事件流。"""

import argparse, base64, json, sys, time
from pathlib import Path
import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--file", type=Path)
    parser.add_argument("--pages", default="1-3")
    parser.add_argument("--query", default="")
    parser.add_argument("--engine", choices=["Crossref", "Brave"], default="Crossref")
    parser.add_argument(
        "--task", default="请根据资料汇总要点，标明证据来源和需要进一步核查的内容。"
    )
    parser.add_argument("--stream", choices=["Codex", "dsh"])
    args = parser.parse_args()
    with httpx.Client(
        base_url=f"http://127.0.0.1:{args.port}/api/",
        headers={"X-AgentLens": "1"},
        trust_env=False,
        timeout=30,
    ) as client:

        def send(url, body):
            response = client.post(url, json=body)
            if response.is_error:
                raise SystemExit(
                    "请求失败：" + str(response.status_code) + "，请检查服务及输入格式"
                )
            return response.json()

        if args.stream:
            # 不启动外部命令，只读取用户显式管道传入的结构化事件
            key = ""
            for line in sys.stdin.buffer:
                if not line.strip():
                    continue
                record = json.loads(line.decode("utf-8-sig"))
                if not isinstance(record, dict):
                    raise SystemExit("需要每行一个 JSON 对象")
                if not key:
                    key = send(
                        "feed", dict(source=args.stream, key="", records=[record])
                    )
                    print("观察编号", key, flush=True)
                else:
                    send("feed", dict(source=args.stream, key=key, records=[record]))
            if key:
                send("feed", dict(source=args.stream, key=key, records=[], final=True))
            return
        if args.file and args.file.stat().st_size > 16 * 1024 * 1024:
            raise SystemExit("文件超过 16 MB")
        key = send(
            "research",
            dict(
                model=args.model,
                engine=args.engine,
                prompt=args.task,
                query=args.query,
                pages=args.pages,
                filename=args.file.name if args.file else "",
                content=base64.b64encode(args.file.read_bytes()).decode()
                if args.file
                else "",
            ),
        )
        print("运行编号", key, flush=True)
        seen = 0
        while True:
            res = client.get("run/" + key)
            res.raise_for_status()
            r = res.json()
            for e in r["events"][seen:]:
                print(e["name"], e["status"], flush=True)
            seen = len(r["events"])
            if r["status"] not in ["执行中", "排队中"]:
                break
            time.sleep(0.6)
        if not r.get("report"):
            raise SystemExit("任务未生成报告，请查看轨迹")
        target = Path.cwd() / (key + ".md")
        with target.open("x", encoding="utf-8") as out:
            out.write(r["report"])
        print(target)


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPError:
        raise SystemExit("请检查 AgentLens 服务地址和端口，确认启动脚本正在运行")
