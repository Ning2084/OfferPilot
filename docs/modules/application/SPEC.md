# 模块规格：投递跟踪（application）v1

> 状态：**已授权开工**（2026-12-12：继续完成下一模块）  
> 前置：salary 已交付；API **8011**  
> 依据：SOP Skill **S7 `application_review`**；`GET/PATCH /api/application*`；路由 `/application`

---

## 1. 目标

用户手动登记投递并更新状态，系统按方向聚合进展率，输出复盘结论与下一步行动（样本不足时仅描述性统计）。

## 2. 范围

### 必须

- `/application`；工作台与侧栏可进入  
- 创建 / 列表（可按状态过滤）/ 更新状态  
- 看板统计：各状态数量、按方向进展  
- Skill `application_review`；关键词：投递|复盘|进度|被拒|offer  
- JWT 隔离  

### 非目标

- 自动投递；对接招聘平台；S4 改写  

### 状态枚举

`applied` 已投 · `viewed` 已读 · `interview` 面试 · `offer` Offer · `rejected` 挂 · `withdrawn` 撤回

---

## 3. 卖点

1. **Skill `application_review`**：方法可插拔  
2. **事件流看板**：手动回填、可追踪  
3. **方向聚合**：进展率 + 连续被拒下调权重建议  
4. **样本门槛**：&lt;5 条不做权重调整，避免误导  

---

## 4. API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/application/list` | `?status=` 可选 |
| POST | `/api/application` | 创建 |
| PATCH | `/api/application/{id}` | 更新 status/note |
| GET | `/api/application/review` | 复盘结论 |

## 5. 验收

- [x] SPEC  
- [x] CRUD + review  
- [x] `/application`  
- [x] 样本不足降级  
