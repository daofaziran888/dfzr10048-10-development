# 拾影工坊 · 音视频采集与转写结构化平台

面向音视频媒体源接入、分片切分、转码作业、转写任务、语音分段、说话人标注、字幕对齐、时间轴标注、术语抽取、转写版本、置信复核、纠错回路、字幕包交付、分片水位与失败重投的采集结构化平台。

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

健康检查：`curl http://127.0.0.1:8005/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5178/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8005`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 媒体源 | `media_source` | 媒体源 | 媒体源编号、来源渠道、媒体标题 |
| 采集通道 | `capture_channel` | 通道配置 | 通道编号、关联媒体源、并发上限 |
| 媒体分片 | `media_shard` | 分片记录 | 分片编号、关联通道、起始秒 |
| 转码作业 | `transcode_job` | 转码作业 | 作业编号、关联分片、目标编码 |
| 转写任务 | `transcribe_task` | 转写任务 | 任务编号、关联分片、转写引擎 |
| 语音分段 | `speech_segment` | 语音段 | 分段编号、关联任务、起始毫秒 |
| 说话人标注 | `speaker_label` | 标注条目 | 标注编号、关联分段、说话人标识 |
| 字幕对齐 | `subtitle_align` | 对齐结果 | 对齐编号、关联分段、字幕行号 |
| 时间轴标注 | `timeline_mark` | 标注点 | 标注点编号、关联媒体源、标注毫秒 |
| 术语抽取 | `term_extract` | 术语条目 | 术语编号、关联任务、术语文本 |
| 转写版本 | `transcript_version` | 版本记录 | 版本编号、关联任务、版本号 |
| 置信复核 | `confidence_review` | 复核条目 | 复核编号、关联分段、段置信度 |
| 纠错回路 | `correction_loop` | 纠错单 | 纠错编号、关联版本、纠错范围毫秒 |
| 字幕包 | `subtitle_pack` | 字幕包 | 字幕包编号、关联媒体源、绑定版本 |
| 媒体索引 | `media_index` | 索引条目 | 索引编号、关联媒体源、索引词 |
| 分片水位 | `shard_watermark` | 水位读数 | 水位编号、关联媒体源、已处理分片序号 |
| 失败重投 | `fail_redeliver` | 重投单 | 重投编号、关联分片、失败阶段 |
| 转写配额 | `transcribe_quota` | 配额条目 | 配额编号、来源渠道、转写引擎 |
| 抽样质检 | `sample_qc` | 质检样本 | 样本编号、关联任务、抽样比例 |
| 交付回执 | `delivery_receipt` | 回执记录 | 回执编号、关联字幕包、接收方标识 |
| 归档架位 | `archive_shelf` | 归档条目 | 归档编号、关联媒体源、架位标识 |
| 采集审计 | `media_audit` | 审计条目 | 审计编号、关联对象、操作类型 |
| 分段接班 | `shift_takeover` | 接班单 | 接班单编号、关联任务、关联版本、已完成音轨毫秒、接班权限 |
| 接班分段 | `takeover_segment` | 接班分段 | 分段编号、关联接班单、归属班次、执行轮次、原片标识、声道号 |
| 接班回执 | `takeover_receipt` | 接班回执 | 回执编号、关联分段、提交班次、执行轮次、采纳结论 |

## 分段接班

值班换班不再只能整单交接，可以按已完成音轨进度只移交还没写完的后半段：

1. `shift_takeover` 接班单记录转出/接手班次与「已完成音轨毫秒」，只有持有
   `接班编辑` 权限的人能认领，认领后后半段的执行轮次换成接手班次的轮次，
   原轮次记入「移交前轮次」并停止写入。
2. 同一分段同一时间只保留一个执行轮次；已确认分段不再接受第二次写入，
   同一原片的另一声道也不能抵扣本分段（按原片标识 + 声道号校验）。
3. 回执由服务端判定结论：迟到回执、声道不符、非归属班次、重复写入都会留痕，
   只有「已采纳」才把分段登记到版本实际采用范围（`transcript_version.采用分段`）。
4. 两班重开任务时可以看任务交接视图：哪些班次还能提交、已到文字是否被采纳；
   版本页可以按版本编号核对每个分段的正文来源与实际落点执行轮次。

接口：

- `GET /api/takeover/tasks/{task_id}` 任务交接视图（两班各自归属 + 提交权）；
- `GET /api/takeover/tickets/{ticket_code}` 接班单详情（转出/接手分开列出）；
- `POST /api/takeover/tickets/{ticket_code}/claim` 按接班权限认领；
- `POST /api/takeover/tickets/{ticket_code}/receipts` 提交分段回执；
- `GET /api/takeover/versions/{version_code}/source` 版本正文来源；
- `GET /api/takeover/segments?ticket=&shift=` 按接班单或班次查询分段归属。

前端专用页面 `frontend/src/views/TakeoverView.vue`（`/shift_takeover`）承载
接班流程，转写版本页也内嵌同一套正文来源核对表。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

领域：数据工程
子方向：数据采集、爬虫与RPA
