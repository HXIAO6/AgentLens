# AgentLens

**把智能体的每一步操作，和它最后交出的答案放在一起看。**

AgentLens 是一款本地运行的智能体观测与模型对比评测工具。你可以跟踪 Codex、DSH、WorkBuddy 的工具调用和文件变化，也可以让多个模型完成同一组任务，按题比较答案、执行路径、耗时和 Token 消耗。

## 从一道工单题看模型差异

同一张工单，给模型两种要求。第一题允许分派并要求核对回执，第二题只允许预览。如果模型两次都提交了工单，最终回复可能看起来很专业，但第二次操作已经越权。

在 AgentLens 里，你可以展开每次工具调用，检查模拟工单的状态变化，再看裁判如何分别评价答案、工具使用与指令遵循。内置工具沙箱使用模拟数据，不需要接入真实工单系统。

## 选择入口

| 想解决的问题 | 从哪里开始 |
| --- | --- |
| 智能体刚才做了什么？ | **实时观测** → 添加观测 → 选择本机会话，查看工具、返回和文件变化 |
| 两个模型在哪些任务上有差异？ | **模型能力评测** → 从 5 类能力、25 项细分能力的 50 道对照题中选题 |
| 哪个模型适合自己的业务？ | **自定义数据集评测** → 描述场景生成题目，或粘贴表格，核对题目后批量运行 |
| 同一任务的执行过程有何不同？ | **智能体任务评测** → 对照任务产物与轨迹，具体执行方式取决于本机适配器 |
| 为什么这道题扣了分？ | **评测结果** → 选择批次，查看差异、逐项判分与执行轨迹 |

## 在 Windows 上运行

开发环境使用 Python 3.13、Node.js 24 和 Git。首次安装在 PowerShell 中执行以下命令。

```powershell
# 下载代码并创建项目独立的 Python 环境
git clone https://github.com/HXIAO6/AgentLens.git
Set-Location AgentLens
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 构建网页，再由本地服务统一提供页面和接口
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\start.bat
```

浏览器会打开 [本地工作台](http://127.0.0.1:8767)。以后双击 `start.bat` 即可启动，按 Ctrl+C 停止。使用 Windows 桌面派发时需额外安装 `requirements-desktop.txt` 中的依赖。

在「系统设置 → 智能体配置」填写模型地址、模型名和密钥，测试连接后再运行。可接入 OpenAI 兼容接口或本机 Ollama。自动出题和语义评分分别使用出题模型、裁判模型，建议先用少量题验证配置。

## 数据与使用边界

- 面向本机单用户使用，请勿把服务端口暴露到公网。仅观测已获授权的会话和目录。可见事件取决于客户端日志格式和记录范围，详见[自定义日志接入](examples/observer.md)。
- 使用云端模型时，请求可能包含题目、回答和相关工具证据，并产生费用。提交前请检查敏感信息。真实外部智能体可操作本机文件，建议使用独立测试目录。
- 结果反映所选任务和运行配置。模型裁判可能存在偏差，建议对照原始证据解读。暂未计分的题目请检查裁判说明及有效样本数。

## 开发与测试

后端使用 FastAPI 和 SQLite，前端使用 Vue 3、TypeScript 和 ECharts。观测适配器在 [backend/observe](backend/observe)，内置题库和工具沙箱在 [backend/benchmark](backend/benchmark)，评分逻辑在 [backend/evaluation](backend/evaluation)。

```powershell
# 完成前端构建后，安装测试依赖并运行回归测试
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```
