# 野生动物追踪与研究系统

生态学家、野外考察队员和数据分析师共同追踪野生动物活动轨迹，记录行为观测数据，分析种群迁徙规律后按研究周期汇总报告。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 物种登记 | `species_register` | 物种档案 | 物种名称、保护等级、分布区域 |
| 追踪设备 | `tracking_device` | 设备档案 | 设备编号、设备类型、佩戴对象 |
| 位置记录 | `location_record` | 位置数据 | 设备编号、经纬度、海拔高度 |
| 行为观测 | `behavior_observe` | 观测记录 | 观测对象、行为类型、起止时间 |
| 栖息地调查 | `habitat_survey` | 调查数据 | 调查区域、植被类型、水源距离 |
| 种群普查 | `population_census` | 普查记录 | 普查区域、目标物种、调查方法 |
| 迁徙路线 | `migration_track` | 迁徙路径 | 追踪个体、起点区域、途经区域 |
| 救护记录 | `rescue_record` | 救护档案 | 救护对象、发现地点、伤病情況 |
| 遗传样本 | `genetic_sample` | 样本档案 | 样本编号、来源个体、样本类型 |
| 巡护记录 | `patrol_record` | 巡护日志 | 巡护路线、巡护人员、发现情况 |
| 影像档案 | `photo_archive` | 影像记录 | 拍摄对象、拍摄地点、影像类型 |
| 研究成果 | `research_output` | 研究产出 | 成果标题、研究主题、作者团队 |
| 威胁评估 | `threat_assessment` | 评估报告 | 评估对象、威胁类别、威胁程度 |
| 装备管理 | `equipment_mgmt` | 装备档案 | 装备名称、装备类型、购入日期 |
| 公众宣教 | `public_education` | 宣教资料 | 资料名称、宣教主题、目标受众 |
| 合作项目 | `cooperation_project` | 项目档案 | 项目名称、合作机构、项目周期 |
| 数据分析 | `data_analysis` | 分析记录 | 分析主题、数据来源、分析方法 |
| 年度总结 | `annual_summary` | 总结报告 | 报告年份、覆盖物种、主要发现 |

## 外队复勘授权与交接

合作项目可以给外队（受托调查员）发放「外队复勘凭证」。凭证绑定项目、合作机构、
调查员和授权区块，跨机构提交栖息地调查报告时必须同时满足：

- 凭证当前有效，未被撤回；
- 提交记录的项目归属与凭证一致；
- 区域代码落在凭证授权区块内——同名地点不算同一区块；
- 提交机构/调查人就是凭证上的受托方。

受理结果决定报告能否进入下一轮复查：完整材料受理通过并取得本轮唯一审阅签认；
半份材料受理待补件，暂不进入下一轮复查。换班撤权时，原队已上传的在途成果挂到
补件接办人名下，接办队补齐后取得唯一有效签认。撤权前已签认的报告沿用历史区块
授权，原队、原凭证和区块出处都保留。

接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/recheck/credentials` | 凭证列表（含撤回状态） |
| POST | `/api/recheck/credentials` | 发放凭证 |
| POST | `/api/recheck/credentials/{no}/revoke` | 有效撤权并移交在途成果 |
| GET | `/api/recheck/regions` | 项目区域代码登记 |
| POST | `/api/recheck/scope-check` | 只校验授权范围，不写回执 |
| POST | `/api/recheck/reports` | 外队提交复勘报告 |
| GET | `/api/recheck/receipts` | 回执列表 |
| POST | `/api/recheck/receipts/{no}/complete` | 接办队补齐并签认 |
| GET | `/api/recheck/receipts/{no}/provenance` | 回执出处（撤权后仍可查） |
| GET | `/api/recheck/rounds` | 按样线核对本轮签认与在途接办人 |

合作项目档案也可以走通用动作接口转发复勘动作：
`POST /api/cooperation_project/{id}/actions`，请求体为
`{"action": "发放复勘凭证" | "撤回复勘凭证", "values": {区域代码, 调查人, ...}}`。
这两个动作需要 `values` 补区块和调查人，所以不出现在工作台的逐行动作按钮里，
统一由「复勘凭证与交接」面板操作。项目档案的 `项目编号`（种子数据为
`DEMO-P-01`～`DEMO-P-03`）与授权项目必须一致。
栖息地调查记录带 `项目编号`、`区域代码`、`外队复勘凭证号` 时按跨机构流程校验；
不带这些字段的本地调查仍按原流程流转。

工作台上栖息地调查与合作项目两个模块都提供「复勘凭证与交接」面板：发放凭证、
有效撤权、按样线核对本轮有效签认和补件接办人、由接办队补齐。演示数据已带
`DEMO-P-01` 北区/南区和 `DEMO-P-02` 北区/南区，其中北区是不同项目下的同名区块，
用来验证同名地点不会互相放行。

测试：

```bash
cd backend
.venv/bin/python tests/test_recheck.py       # 26 项复勘/交接断言
.venv/bin/python tests/test_cross_module.py  # 原有 21 项跨模块断言
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

领域：应用开发
子方向：web前端/全栈开发
