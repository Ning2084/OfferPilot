# 模块规格：薪资测算（salary）v1

> 状态：**已授权开工**（2026-12-12：完成下一模块 + 前端美化并行）  
> 前置：interview 已交付；API **8011**  
> 依据：SOP Skill **S6 `salary_plan`**；`GET /api/salary/estimate`；路由 `/salary`

---

## 1. 目标

输入岗位/城市/年限（及可选期望），输出 **P25/P50/P75、建议要价、三档策略与谈判话术**。

## 2. 范围

### 必须

- `/salary`；工作台可用  
- `GET /api/salary/estimate?role&city&years&expect?`  
- Skill `salary_plan`；对话关键词：薪资|待遇|要价|谈判|offer  
- 无外部数据：内置表 + 降级标注 `degraded`

### 非目标

- 实时爬取；个税精算；自动投递

---

## 3. 卖点

1. **Skill `salary_plan`**：方法可插拔  
2. **分位推演**：城市基准 × 年限系数 × 职级档  
3. **三档要价**：保守 / 目标 ask / 理想  
4. **谈判话术**：可复制 script[]

---

## 4. 输出契约

```json
{
  "role": "后端工程师",
  "city": "上海",
  "years": 3,
  "p25": 22, "p50": 28, "p75": 35,
  "ask": 30,
  "bands": {"conservative": 26, "target": 30, "stretch": 34},
  "script": ["..."],
  "currency": "K/月·税前",
  "sample_size": 120,
  "degraded": false,
  "warnings": []
}
```

## 5. 验收

- [x] SPEC  
- [x] estimate API  
- [x] `/salary`  
- [x] 无 Key 可跑  
