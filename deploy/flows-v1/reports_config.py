from pathlib import Path
import sys, yaml

def enable(cfg):
    name = "reports_sandbox"
    if not any(x["name"]=="reports" for x in cfg["tool_groups"]):
        cfg["tool_groups"].append({"name":"reports"})
    cfg["tools"] = [t for t in cfg["tools"] if t["name"] != name]
    cfg["tools"].append(dict(name=name, group="reports", use="reports_tool:reports_sandbox"))
    cfg.setdefault("subagents",{}).setdefault("custom_agents",{})["reports"] = dict(
        description="工业检测报告联调。用户明确要求 reports 沙箱时，用 task 委派给 reports，传本轮上传 PDF 的原始文件名。取得结果后主智能体用 present_files 展示 PDF 和 JSON，明确仅为模拟。",
        system_prompt="你是 reports 开发沙箱子智能体。只在用户明确授权沙箱时调用 reports_sandbox 一次，filename 为当前会话上传的准确 PDF 文件名。缺少文件则要求用户上传。原样返回工具给出的任务号、两个输出路径及模拟声明。不得推断真实结论，失败不重试。",
        tools=[name],skills=[],max_turns=4,timeout_seconds=150)
    return cfg

if __name__=="__main__":
    path=Path("dev/config.yaml")
    assert path.resolve()==Path("D:/项目/flows/dev/config.yaml").resolve()
    config=enable(yaml.safe_load(path.read_text(encoding="utf8")))
    path.write_text(yaml.safe_dump(config,allow_unicode=True,sort_keys=False),encoding="utf8",newline="\n")
