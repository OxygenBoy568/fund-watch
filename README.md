# 基金观察 · Fund Watch

本地运行的公开基金研究工具。React 19、TypeScript 与 Vite 负责页面。Python 标准库提供同源 HTTP 服务。预测、归类及离线实验在单独的 Python 3.12 环境运行。

## 启动

当前机器已安装前端依赖和计算环境。访问 [基金市场](http://127.0.0.1:8765/overview)。以后可以双击 `start.command` 或在仓库根目录运行以下命令。

```bash
python3 server.py --open
curl --noproxy '*' http://127.0.0.1:8765/api/health
```

在新检出的仓库中，先安装 Python 3.9+、Node.js 22、npm、Git 和 curl。计算进程使用 POSIX 文件锁。以下命令面向 macOS。

```bash
make install
bash evaluation/setup.sh
python3 server.py --open
```

- `make install` 按锁文件安装并构建前端。以后修改代码用 `make build` 或在 frontend 内用 `npm run watch`，浏览器始终访问 Python 服务。
- 只看市场、管理关注或查看已有批次可跳过计算环境。仅做归类可用 `bash evaluation/setup.sh --compute-only`。完整安装会下载两个固定版本的模型和 FinCast 源码，需要数 GB 空间，校验通过后才可推理。可用 `HF_ENDPOINT` 指定模型下载站。模型、第三方源码和生成的数据不进入 Git。
- 默认仅监听本机，支持 `--host 127.0.0.1 --port 8765 --cache-seconds 300`。端口占用时可用 8766。Ctrl+C 停 Web 和常驻单只推理进程，已启动的批量工作进程可继续运行。不要通过公网反向代理暴露服务。
- 关注记录保存在当前浏览器当前源的 IndexedDB。协议、主机名或端口变化会切换存储空间。首次启动迁移旧记录，无旧数据时初始化一个示例。行情、模型和批次不会读写个人关注库。

## 页面与数据口径

| 入口 | 操作与数据来源 |
| --- | --- |
| [市场](http://127.0.0.1:8765/overview) | 在普通榜、货币收益榜和公开目录之间切换。榜单使用天天基金披露的收益，曲线按历史净值复权，固定净值货币基金按万份收益复利估算。 |
| [关注](http://127.0.0.1:8765/watch) | 按月、半年和一年收益自定义评分。非零权重的参与项缺失时得分不可用。按数值查询会先获取全部候选行情再分页。 |
| [单月预测](http://127.0.0.1:8765/forecast) | 先选抽样率，再点击发起预测。Chronos-2 按每只基金实际一年观测数分桶，返回未来 20 个交易日的 q10、q50、q90。排序以完整精度计算，下载包含整批成功记录。 |
| [走势归类](http://127.0.0.1:8765/clusters) | 从市场构建新样本或沿用已发布样本。只改变目标数时复用基础组，切换计算区间时重建相似关系。持仓根据报告期与公告日同时核实。 |

初次运行的批量页面为空。打开单只详情会按需请求预测，页面浏览不会自动启动全市场任务。真实批次需要联网并通过净值新鲜度检查。可从 1% 抽样开始，检查量随公开目录变化。100% 仍会排除数据不足或模型不适用的份额。模型区间不保证未来实际值，净值换算假定期间没有新的分红、拆分或折算。

**交易日历** 集中在 `forecasting/calendar.py`。2026 年采用[深交所公告](https://investor.szse.cn/disclosure/notice/general/t20251222_618087.html)。2027 年按[国务院办公厅节假日安排](https://www.gov.cn/zhengce/content/202611/content_7085101.htm)及周末休市规则配置，并与[上期所公告](https://www.shfe.cn/publicnotice/notice/202612/t20261218_834543.html)核对。沪深证券交易所年度公告仍待复核，界面标注为估算。调休周末保持休市。未配置的年份会报错。跨境产品使用境内日历估计。

## 代码与运行数据

| 模块 | 职责 |
| --- | --- |
| `frontend/src`、`frontend/public` | 页面、共用 SVG、路由状态、浏览器关注库、精确评分及响应式样式 |
| `server.py`、`market/` | 路由与来源检查、数据接入、复权、缓存、异步任务、文件读写与批次查询 |
| `forecasting/` | 抽样、准入、持久化快照、常驻推理、批量模型、排名与导出 |
| `clustering/` | 产品身份、缺值对齐、相似性阈值、基础组、加权聚类、报告解析 |
| `evaluation/` | 固定版本依赖、模型检查、历史窗口、指标、共同样本对比及诊断 |
| `tests/`、`frontend/tests/` | 固定输入、协议、队列、浏览器交互与回归测试 |

默认在项目内各模块的 `runs/批次名` 原子保存数据。环境变量 `FUND_DATA_ROOT` 可将批次、指针和结果缓存放入独立目录，须对 Web 和 CLI 同时设置。模型仍从项目内读取。

每种任务都有独立的 `latest.json` 和 `web-job.json`。前者指向最近发布结果，后者记录最近网页任务。状态与子进程输出见批次内的 `status.json`、`worker.log`。页面不会自动切换到新任务。打开含 run 的链接可以固定结果。归类的 `input.json` 和 `fine_run_id` 可能引用其他批次，备份时应保留全部依赖目录。

## CLI 与恢复

```bash
python3 fund_market.py 023313 000001 --timeout 12
python3 fund_market.py 023313 --plot 6m --output trend.svg

.venv-eval/bin/python -um forecasting.run --run-id demo_forecast --source-pool all --sample-fraction 0.2 --sample-seed 20261102 --fetch-workers 8 --batch-size 32 --device mps
.venv-eval/bin/python -m forecasting.verify demo_forecast --base http://127.0.0.1:8765
.venv-eval/bin/python -um clustering.run --run-id demo_cluster --sample-fraction 0.2 --cluster-period 6m --target-groups 50
.venv-eval/bin/python -um clustering.run --run-id demo_regroup --base-run demo_cluster --sample-fraction 0.2 --cluster-period 6m --target-groups 60
.venv-eval/bin/python -m clustering.backfill_month
```

相同 ID 和参数重跑会检查冻结输入并复用可用分片。改变模型、抽样、归类区间或其他关键配置时请换 ID。预测支持 `--prepare-only`，随后用原命令去掉该参数继续。来源池可传离线实验 ID。Mac 批量网页推理默认使用 MPS，CLI 可选 cpu、mps、cuda。不同设备和批量大小可能产生数值差异。归类目标超过可设范围会终止该批，不替换已发布结果。

## 验证与离线实验

```bash
make test
bash scripts/acceptance.sh --experiments
```

`make test` 运行本地固定样例、HTTP 测试、TypeScript 检查和生产构建。验收脚本在 work 下新建隔离目录，使用真实公开数据进行 1% 抽样、批量预测、归类和本机 Chrome 测试。默认使用 8876 端口，可设置 PORT。浏览器集成用例需要至少 200 条成功预测和 60 个可生成类目。附加的 `--experiments` 用四只基金执行两轮离线评测。重放文档中的完整规模可运行以下命令。

```bash
.venv-eval/bin/python -um evaluation.run --run-id 20261101_1000_v1 --fund-count 1000 --as-of 2026-10-30 --device mps --batch-size 32
.venv-eval/bin/python -um evaluation.compare_contexts --source-run 20261101_1000_v1 --run-id 20261102_context_comparison_v2
.venv-eval/bin/python -m evaluation.verify_comparison
.venv-eval/bin/python -m evaluation.diagnose_flat
.venv-eval/bin/python -m evaluation.diagnose_data_plot
.venv-eval/bin/python -m evaluation.diagnose_fincast_context
```

V1 对比两套模型和四个基线。V2 仅从原始冻结数据中保留能覆盖较长窗口的基金，比较 120 和 240 个观测。选窗只看验证集。两轮均输出分片、预测 Parquet、指标 CSV、共同成功样本和可用样本汇总。评测存在存续筛选与重叠窗口限制，没有模拟实际交易费用。文档的历史数字需要相同的原始快照才能逐项复现。
