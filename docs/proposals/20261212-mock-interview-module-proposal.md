# 提案：模拟面试模块（interview / S5）

## 背景与目标

主线 Demo 下一站：差距图谱之后进入 **模拟面试**，按 JD+简历定制出题、追问、评分与复盘。

## 使用场景

1. 用户已有简历与 JD，进入 `/interview` 选择上下文与难度，开始一轮 3–5 题面试。  
2. 逐题作答；系统可给出一层追问；结束输出分项评分与复盘清单。  
3. 对话：「开始模拟面试」经 LangGraph 命中 Skill `mock_interview`。

## 拟采用方式

- Skill **`mock_interview`** + 规则题库/评分（无 LLM 可跑）  
- API：`POST /api/interview/start|/{id}/answer|/{id}/finish`  
- 前端 `/interview`；工作台卡片解禁  
- 状态落 Postgres `interviews`（rounds JSONB）

## 产出物 / 验收标准

- SPEC 齐全；联调通过；可演示「出题→作答→追问/评分→复盘」

## 边界与非目标

- 不做语音/视频；不自动改简历；不做薪资/投递  
- S4 简历改写仍跳过（主线优先面试闭环）

## 风险与备选

- 无 LLM 时题面模板化 → 标注 `degraded`；有 Key 时可后续增强

## 待用户确认项

用户已指示「完成下一模块」——按本提案 + SPEC 直接实现。
