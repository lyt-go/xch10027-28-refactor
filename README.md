# 海洋环境监测数据分析系统

海洋学家、监测工程师和数据分析师共同管理海洋监测站点，记录水质与生物多样性数据，分析生态环境变化趋势后按监测周期编制评估报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 站点登记 | `station_register` | 监测站点 | 站点编号、站点名称、所属海域 |
| 水质监测 | `water_quality` | 水质数据 | 监测站点、水温读数、盐度读数 |
| 浮游生物调查 | `plankton_survey` | 浮游生物记录 | 调查站点、网具型号、采样深度 |
| 底栖生物调查 | `benthos_survey` | 底栖生物记录 | 调查站点、底质类型、采样工具 |
| 沉积物分析 | `sediment_analysis` | 沉积物样品 | 采样站点、采样深度、粒度组成 |
| 营养盐监测 | `nutrient_monitor` | 营养盐数据 | 监测站点、硝酸盐浓度、磷酸盐浓度 |
| 赤潮预警 | `red_tide_alert` | 赤潮记录 | 发生海域、优势藻种、藻密度 |
| 海气观测 | `meteorological_obs` | 气象数据 | 观测站点、风速读数、风向数据 |
| 海流测量 | `current_measure` | 海流数据 | 测量站点、流速数据、流向数据 |
| 生物多样性评估 | `biodiversity_index` | 评估记录 | 评估区域、Shannon指数、Simpson指数 |
| 污染源排查 | `pollution_source` | 排查记录 | 排查区域、污染类型、疑似来源 |
| 栖息地制图 | `habitat_map` | 栖息地图层 | 图层名称、覆盖海域、底质类型 |
| 设备部署 | `equipment_deploy` | 设备记录 | 设备编号、设备类型、部署站点 |
| 数据校准 | `data_calibration` | 校准记录 | 仪器编号、校准项目、标准值 |
| 调查航次 | `research_voyage` | 航次档案 | 航次编号、调查海域、起止日期 |
| 模型模拟 | `model_simulation` | 模拟记录 | 模拟主题、模型类型、输入参数 |
| 评价报告 | `assessment_report` | 报告档案 | 报告标题、监测周期、评价海域 |
| 协作单位 | `cooperation_unit` | 协作档案 | 单位名称、协作内容、协作周期 |

## 航次核对与结航准入

航次调查材料原先在**调查航次列表**（`GET /api/research_voyage` 的 `_link_*`）、
**协作链路**（`GET /api/analysis/chain/voyage-to-coop`）和**航次汇总**
（`GET /api/analysis/voyage-survey-report/{航次编号}`）各归集一遍。
现已把航次归集职责收拢到 `backend/app/services/voyage_materials.py`：

- 仍用原有航次号条件——航次号以子串出现在调查记录的 `备注说明` 中——字段与旧返回字段不变；
- 浮游/底栖/沉积物三类在**同一个只读快照**内读取，分项与总量属于同一份材料，并生成
  `signature` 归属指纹；新增登记、删除或改挂航次都会改变指纹；
- 不会把读取中断前后两个时点的数量拼成从未存在过的组合（例如“浮游 1、底栖 0”）。

航次核对轮次（持久化在 SQLite `voyage_checks` 表，核对号形如 `HD-YYYYMMDD-0001`）：

| 接口 | 说明 |
| --- | --- |
| `POST /api/voyage-checks` | 发出本轮核对； body 可带 `voyage_number`、`operator`、`stage`（`plankton/benthos/sediment` 或 浮游/底栖/沉积）、`interrupted`。不带 `stage` 一次归集整份快照；带 `stage` 只留存该类读数并标记「核对中断」，复现读完第一类后回包中断 |
| `GET /api/voyage-checks` | 按 `voyage_number` / `status` 列出轮次 |
| `GET /api/voyage-checks/{核对号}` | 用原核对号恢复：返回轮次留存、当前一致材料 `live` 与 `verdict`（能否结航、是否需重新核对、变更明细、续办责任人） |
| `GET /api/voyage-checks/by-voyage/{航次编号}` | 工作台按原航次号重新打开最近一轮核对结果 |
| `POST /api/voyage-checks/{核对号}/refresh` | 用**同一核对号**刷新，重新归集整份一致材料（恢复/补办后使用） |
| `POST /api/voyage-checks/{核对号}/sign` | 签实整份材料；签实前会校验指纹，材料再变更则要求先刷新 |
| `POST /api/voyage-checks/{核对号}/actions` | 统一动作：`恢复核对/刷新/重新核对` → refresh；`签实/确认签实` → sign |
| `POST /api/research_voyage/{id}/actions` | 原动作接口同样支持 `发起核对`，以及 `恢复核对`/`签实核对` 等（`remark` 可携带原核对号，缺省取该航次最近一轮）；`完成航次` 受准入控制 |
| `PATCH/PUT /api/{module}/{id}` | 局部更新白名单字段，用于底栖复查把条目改挂到其他航次（请求体 `{"values":{...}}` 或直接 `{字段:值}`） |

结航规则（`ResearchVoyageService`）：

- 航次**没有任何核对轮次**时，保持原有状态机行为（兼容示例数据与通用演示）；
- 一旦进入核对流程，`完成航次` 仅当存在一轮**已签实且签实指纹与当前归属一致**的核对时才把
  航次置为 `已完成`，并在航次记录上写入 `结航核对号` 与 `结航材料`（数量来自该份签实快照）；
- 否则不结案：航次状态置为 `待补`，记录 `待补原因`、`待补核对号`、`续办人/续办职责`，
  动作返回 `{ok:false, message, assessment}`；用原核对号刷新/重新核对、签实后可再次办理完成航次，
  补办可连续进行。续办人优先取发生归属更正的分类记录经办人（如底栖调查人），
  其次取航次参与人员首位。

前端「调查航次」工作台新增「航次核对」面板（`WorkbenchView.vue` +
`composables/useVoyageCheck.ts`），可输入原航次号重新打开核对结果、按核对号恢复、
同号刷新、签实，并在下方航次表直接办理「完成航次」；被拦截时行状态刷新为「待补」并展示原因。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
